package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"syscall"
)

// stagedNative keeps the verified image and its fresh containing directory open
// without write/delete sharing until both SDK sessions have finished.
type stagedNative struct {
	Path      string
	SHA       string
	Size      int
	file      *os.File
	directory *os.File
	root      *os.File
}

func (s *stagedNative) Close() {
	if s.Path == "" {
		return
	}
	s.Path = ""
	if s.file != nil {
		s.file.Close()
		s.file = nil
	}
	if s.directory != nil {
		s.directory.Close()
		s.directory = nil
	}
	if s.root != nil {
		s.root.Close()
		s.root = nil
	}
	// Retain staged artifacts with the replay cache for inspection. Never remove
	// a pathname here: creation may have failed or its entry may be replaced.
}

func readLocked(path string, directory bool) (*os.File, error) {
	name, err := syscall.UTF16PtrFromString(path)
	if err != nil {
		return nil, err
	}
	flags := uint32(syscall.FILE_ATTRIBUTE_NORMAL | syscall.FILE_FLAG_OPEN_REPARSE_POINT)
	if directory {
		flags = syscall.FILE_FLAG_BACKUP_SEMANTICS | syscall.FILE_FLAG_OPEN_REPARSE_POINT
	}
	handle, err := syscall.CreateFile(name, syscall.GENERIC_READ, syscall.FILE_SHARE_READ, nil, syscall.OPEN_EXISTING, flags, 0)
	if err != nil {
		return nil, err
	}
	var info syscall.ByHandleFileInformation
	if err := syscall.GetFileInformationByHandle(handle, &info); err != nil {
		syscall.CloseHandle(handle)
		return nil, err
	}
	if info.FileAttributes&syscall.FILE_ATTRIBUTE_REPARSE_POINT != 0 || (info.FileAttributes&syscall.FILE_ATTRIBUTE_DIRECTORY != 0) != directory {
		syscall.CloseHandle(handle)
		return nil, fmt.Errorf("staged path must be a regular file or directory without a reparse point")
	}
	return os.NewFile(uintptr(handle), path), nil
}

func stageNative(source string) (s *stagedNative, err error) {
	if !strings.EqualFold(filepath.Ext(source), ".exe") {
		return nil, fmt.Errorf("Windows replay requires an explicit .exe path")
	}
	// Stage immediately under the held drive root: no mutable TEMP ancestor
	// remains in the executable's launch path.
	root := `D:\`
	rootHandle, err := readLocked(root, true)
	if err != nil {
		return nil, err
	}
	directory, err := os.MkdirTemp(root, "h0-native-")
	if err != nil {
		rootHandle.Close()
		return nil, err
	}
	s = &stagedNative{Path: filepath.Join(directory, "h0-mcp.exe"), root: rootHandle}
	cleanup := s
	defer func() {
		if err != nil {
			cleanup.Close()
		}
	}()
	s.directory, err = readLocked(directory, true)
	if err != nil {
		return nil, err
	}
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
