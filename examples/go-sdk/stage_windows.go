package main

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"unsafe"
)

// Every directory in the launch path stays open without write/delete sharing.
// Cleanup only closes owned handles and never deletes a pathname.
type stagedNative struct {
	Path      string
	SHA       string
	Size      int
	file      *os.File
	directory *os.File
	ancestors []*os.File
}

func (s *stagedNative) Close() {
	s.Path = ""
	if s.file != nil {
		s.file.Close()
		s.file = nil
	}
	if s.directory != nil {
		s.directory.Close()
		s.directory = nil
	}
	for index := len(s.ancestors) - 1; index >= 0; index-- {
		s.ancestors[index].Close()
	}
	s.ancestors = nil
}

func extendedWindowsPath(path string) string {
	if strings.HasPrefix(path, `\\?\`) {
		return path
	}
	if strings.HasPrefix(path, `\\`) {
		return `\\?\UNC\` + path[2:]
	}
	return `\\?\` + path
}

func validateLockedHandle(handle syscall.Handle, path string, directory bool) (*os.File, error) {
	var info syscall.ByHandleFileInformation
	if err := syscall.GetFileInformationByHandle(handle, &info); err != nil {
		syscall.CloseHandle(handle)
		return nil, err
	}
	if info.FileAttributes&syscall.FILE_ATTRIBUTE_REPARSE_POINT != 0 || (info.FileAttributes&syscall.FILE_ATTRIBUTE_DIRECTORY != 0) != directory {
		syscall.CloseHandle(handle)
		return nil, fmt.Errorf("staged path must have the expected type without a reparse point")
	}
	return os.NewFile(uintptr(handle), path), nil
}

func readLocked(path string, directory bool) (*os.File, error) {
	name, err := syscall.UTF16PtrFromString(extendedWindowsPath(path))
	if err != nil {
		return nil, err
	}
	flags := uint32(syscall.FILE_ATTRIBUTE_NORMAL | syscall.FILE_FLAG_OPEN_REPARSE_POINT)
	if directory {
		flags = syscall.FILE_FLAG_BACKUP_SEMANTICS | syscall.FILE_FLAG_OPEN_REPARSE_POINT
	}
	access := uint32(syscall.GENERIC_READ)
	if directory {
		access = 0x1000a0
	} // SYNCHRONIZE | FILE_READ_ATTRIBUTES | FILE_TRAVERSE, no listing.
	handle, err := syscall.CreateFile(name, access, syscall.FILE_SHARE_READ, nil, syscall.OPEN_EXISTING, flags, 0)
	if err != nil {
		return nil, err
	}
	return validateLockedHandle(handle, path, directory)
}

type nativeUnicodeString struct {
	Length, MaximumLength uint16
	Buffer                *uint16
}
type nativeObjectAttributes struct {
	Length                                       uint32
	RootDirectory                                syscall.Handle
	ObjectName                                   *nativeUnicodeString
	Attributes                                   uint32
	SecurityDescriptor, SecurityQualityOfService uintptr
}
type nativeIOStatus struct{ Status, Information uintptr }

var ntCreateFile = syscall.NewLazyDLL("ntdll.dll").NewProc("NtCreateFile")

// FILE_CREATE returns the new directory already locked. A pre-existing entry,
// including a junction, fails instead of being followed or reopened.
func createLockedDirectory(parent *os.File, name, path string) (*os.File, error) {
	if name == "" || name == "." || name == ".." || strings.ContainsAny(name, `\/:`) {
		return nil, fmt.Errorf("invalid directory component")
	}
	text, err := syscall.UTF16FromString(name)
	if err != nil {
		return nil, err
	}
	if len(text)*2 > 65534 {
		return nil, fmt.Errorf("directory component is too long")
	}
	unicode := nativeUnicodeString{Length: uint16((len(text) - 1) * 2), MaximumLength: uint16(len(text) * 2), Buffer: &text[0]}
	attributes := nativeObjectAttributes{RootDirectory: syscall.Handle(parent.Fd()), ObjectName: &unicode, Attributes: 0x40}
	attributes.Length = uint32(unsafe.Sizeof(attributes))
	var handle syscall.Handle
	var status nativeIOStatus
	result, _, _ := ntCreateFile.Call(uintptr(unsafe.Pointer(&handle)), 0x1000a0, uintptr(unsafe.Pointer(&attributes)), uintptr(unsafe.Pointer(&status)), 0, 0x10, syscall.FILE_SHARE_READ, 2, 0x200021, 0, 0)
	runtime.KeepAlive(text)
	runtime.KeepAlive(unicode)
	runtime.KeepAlive(attributes)
	runtime.KeepAlive(parent)
	if int32(uint32(result)) < 0 {
		return nil, fmt.Errorf("exclusive directory creation failed: NTSTATUS 0x%08x", uint32(result))
	}
	if status.Information != 2 {
		syscall.CloseHandle(handle)
		return nil, fmt.Errorf("directory was not newly created")
	}
	return validateLockedHandle(handle, path, true)
}

// Resolve the actual existing directory through a Windows handle. EvalSymlinks
// can leave junction paths lexical on Windows; subsequent anchoring rejects any
// new reparse component if the configuration changes during this resolution.
func finalDirectoryPath(path string) (string, error) {
	name, err := syscall.UTF16PtrFromString(extendedWindowsPath(path))
	if err != nil {
		return "", err
	}
	handle, err := syscall.CreateFile(name, 0x1000a0, syscall.FILE_SHARE_READ|syscall.FILE_SHARE_WRITE|syscall.FILE_SHARE_DELETE, nil, syscall.OPEN_EXISTING, syscall.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if err != nil {
		return "", err
	}
	defer syscall.CloseHandle(handle)
	var info syscall.ByHandleFileInformation
	if err := syscall.GetFileInformationByHandle(handle, &info); err != nil {
		return "", err
	}
	if info.FileAttributes&syscall.FILE_ATTRIBUTE_DIRECTORY == 0 {
		return "", fmt.Errorf("work folder must be a directory")
	}
	proc := syscall.NewLazyDLL("kernel32.dll").NewProc("GetFinalPathNameByHandleW")
	buffer := make([]uint16, 512)
	for {
		length, _, callErr := proc.Call(uintptr(handle), uintptr(unsafe.Pointer(&buffer[0])), uintptr(len(buffer)), 0)
		if length == 0 {
			return "", callErr
		}
		if int(length) < len(buffer) {
			break
		}
		buffer = make([]uint16, int(length)+1)
	}
	result := syscall.UTF16ToString(buffer)
	if strings.HasPrefix(result, `\\?\UNC\`) {
		result = `\\` + result[8:]
	} else if strings.HasPrefix(result, `\\?\`) {
		result = result[4:]
	}
	return result, nil
}

func resolveSelectedDirectory(path string) (string, error) {
	current, err := filepath.Abs(path)
	if err != nil {
		return "", err
	}
	missing := []string{}
	for {
		_, err = os.Lstat(current)
		if err == nil {
			break
		}
		if !os.IsNotExist(err) {
			return "", err
		}
		parent := filepath.Dir(current)
		if parent == current {
			return "", err
		}
		missing = append(missing, filepath.Base(current))
		current = parent
	}
	resolved, err := finalDirectoryPath(current)
	if err != nil {
		return "", err
	}
	for index := len(missing) - 1; index >= 0; index-- {
		resolved = filepath.Join(resolved, missing[index])
	}
	return resolved, nil
}

func anchorDirectory(path string) (resolved string, handles []*os.File, err error) {
	resolved, err = resolveSelectedDirectory(path)
	if err != nil {
		return "", nil, err
	}
	volume := filepath.VolumeName(resolved)
	if volume == "" {
		return "", nil, fmt.Errorf("work folder must have an absolute Windows root")
	}
	root := volume + string(os.PathSeparator)
	relative, err := filepath.Rel(root, resolved)
	if err != nil {
		return "", nil, err
	}
	first, err := readLocked(root, true)
	if err != nil {
		return "", nil, err
	}
	handles = append(handles, first)
	success := false
	defer func() {
		if !success {
			for index := len(handles) - 1; index >= 0; index-- {
				handles[index].Close()
			}
			handles = nil
		}
	}()
	current := root
	if relative != "." {
		for _, component := range strings.Split(relative, string(os.PathSeparator)) {
			candidate := filepath.Join(current, component)
			next, openErr := readLocked(candidate, true)
			if os.IsNotExist(openErr) {
				next, openErr = createLockedDirectory(handles[len(handles)-1], component, candidate)
			}
			if openErr != nil {
				return "", handles, openErr
			}
			handles = append(handles, next)
			current = candidate
		}
	}
	success = true
	return current, handles, nil
}

func stageNative(source, workRoot string) (s *stagedNative, err error) {
	if !strings.EqualFold(filepath.Ext(source), ".exe") {
		return nil, fmt.Errorf("Windows replay requires an explicit .exe path")
	}
	root, ancestors, err := anchorDirectory(workRoot)
	if err != nil {
		return nil, err
	}
	s = &stagedNative{ancestors: ancestors}
	cleanup := s
	defer func() {
		if err != nil {
			cleanup.Close()
		}
	}()
	nonce := make([]byte, 16)
	if _, err = rand.Read(nonce); err != nil {
		return nil, err
	}
	name := "h0-native-" + hex.EncodeToString(nonce)
	directory := filepath.Join(root, name)
	s.directory, err = createLockedDirectory(ancestors[len(ancestors)-1], name, directory)
	if err != nil {
		return nil, err
	}
	s.Path = filepath.Join(directory, "h0-mcp.exe")
	input, err := os.Open(source)
	if err != nil {
		return nil, err
	}
	blob, readErr := io.ReadAll(io.LimitReader(input, 49153))
	input.Close()
	if readErr != nil {
		return nil, readErr
	}
	if len(blob) != 49152 {
		return nil, fmt.Errorf("released native binary size mismatch")
	}
	output, err := os.OpenFile(s.Path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return nil, err
	}
	_, writeErr := output.Write(blob)
	closeErr := output.Close()
	if writeErr != nil {
		return nil, writeErr
	}
	if closeErr != nil {
		return nil, closeErr
	}
	// A replacement before this open is checked by hashing the held descriptor.
	// After it succeeds, ordinary write/delete/rename opens conflict with sharing.
	s.file, err = readLocked(s.Path, false)
	if err != nil {
		return nil, err
	}
	verified, err := io.ReadAll(io.LimitReader(s.file, 49153))
	if err != nil {
		return nil, err
	}
	hash := sha256.Sum256(verified)
	s.SHA = hex.EncodeToString(hash[:])
	s.Size = len(verified)
	if s.SHA != binarySHA || s.Size != 49152 {
		return nil, fmt.Errorf("released native binary mismatch")
	}
	return s, nil
}
