package main

import (
	"crypto/sha256"
	"encoding/hex"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMain(m *testing.M) {
	if marker := os.Getenv("H0_REPLAY_TEST_SHADOW"); marker != "" {
		if err := os.WriteFile(marker, []byte("owned replacement executed"), 0600); err != nil {
			os.Exit(92)
		}
		os.Exit(91)
	}
	os.Exit(m.Run())
}

func nativeFixture(t *testing.T) string {
	t.Helper()
	path := os.Getenv("H0_TEST_BINARY")
	if path == "" {
		t.Fatal("H0_TEST_BINARY must point to the released Windows fixture")
	}
	blob, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	hash := sha256.Sum256(blob)
	if len(blob) != 49152 || hex.EncodeToString(hash[:]) != binarySHA {
		t.Fatal("native fixture mismatch")
	}
	return path
}

func TestStagedImageRemainsProtectedAcrossSessions(t *testing.T) {
	fixture := nativeFixture(t)
	blob, err := os.ReadFile(fixture)
	if err != nil {
		t.Fatal(err)
	}
	source := filepath.Join(t.TempDir(), "source.exe")
	if err := os.WriteFile(source, blob, 0600); err != nil {
		t.Fatal(err)
	}
	staged, err := stageNative(source)
	if err != nil {
		t.Fatal(err)
	}
	directory := filepath.Dir(staged.Path)
	defer staged.Close()
	if staged.Path == source || !strings.EqualFold(filepath.VolumeName(staged.Path), "D:") {
		t.Fatal("image was not staged on D:")
	}
	replacement, err := os.ReadFile(os.Args[0])
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(source, replacement, 0600); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(t.TempDir(), "replacement.txt")
	t.Setenv("H0_REPLAY_TEST_SHADOW", marker)
	for number := 1; number <= 2; number++ {
		if err := os.WriteFile(staged.Path, replacement, 0600); err == nil {
			t.Fatal("staged executable was writable")
		}
		if err := os.Remove(staged.Path); err == nil {
			t.Fatal("staged executable was removable")
		}
		if err := os.Rename(staged.Path, staged.Path+".moved"); err == nil {
			t.Fatal("staged executable was renamable")
		}
		if err := os.Rename(directory, directory+".moved"); err == nil {
			t.Fatal("staging directory was renamable")
		}
		var result report
		if err := sessionTrial(&result, number, []string{"H0 protected"}, staged.Path); err != nil {
			t.Fatal(err)
		}
		if len(result.Comparisons) != 2 || result.PingChecks != 1 || len(result.Sessions) != 1 || result.Sessions[0]["native_exited"] != true || result.Sessions[0]["native_exit_code"] != 0 {
			t.Fatal("native child outcome mismatch")
		}
	}
	if _, err := os.Stat(marker); !os.IsNotExist(err) {
		t.Fatal("owned replacement executed")
	}
	staged.Close()
	if _, err := os.Stat(directory); !os.IsNotExist(err) {
		t.Fatal("owned staging directory was not removed")
	}
}

func TestMutablePathNegativeControl(t *testing.T) {
	source := nativeFixture(t)
	blob, err := os.ReadFile(source)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "mutable.exe")
	if err := os.WriteFile(path, blob, 0600); err != nil {
		t.Fatal(err)
	}
	hash := sha256.Sum256(blob)
	if hex.EncodeToString(hash[:]) != binarySHA {
		t.Fatal("negative-control verification failed")
	}
	var first report
	if err := sessionTrial(&first, 1, []string{"first"}, path); err != nil {
		t.Fatal(err)
	}
	replacement, err := os.ReadFile(os.Args[0])
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, replacement, 0600); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(t.TempDir(), "replacement.txt")
	t.Setenv("H0_REPLAY_TEST_SHADOW", marker)
	var second report
	if err := sessionTrial(&second, 2, []string{"second"}, path); err == nil {
		t.Fatal("mutable-path replacement unexpectedly spoke MCP")
	}
	if got, err := os.ReadFile(marker); err != nil || string(got) != "owned replacement executed" {
		t.Fatalf("replacement was not observed: %q %v", got, err)
	}
}

func TestExtensionlessPathRejectedBeforeStaging(t *testing.T) {
	if _, err := stageNative(filepath.Join(t.TempDir(), "extensionless")); err == nil || !strings.Contains(err.Error(), "explicit .exe path") {
		t.Fatalf("unexpected result: %v", err)
	}
}

func TestOversizedImageRejected(t *testing.T) {
	path := filepath.Join(t.TempDir(), "oversized.exe")
	if err := os.WriteFile(path, make([]byte, 49153), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := stageNative(path); err == nil || !strings.Contains(err.Error(), "size mismatch") {
		t.Fatalf("unexpected result: %v", err)
	}
}

func TestOutsideDTempFallsBackToD(t *testing.T) {
	fixture := nativeFixture(t)
	t.Setenv("TEMP", `C:\not-used-h0-temp`)
	t.Setenv("TMP", `C:\not-used-h0-temp`)
	staged, err := stageNative(fixture)
	if err != nil {
		t.Fatal(err)
	}
	defer staged.Close()
	if !strings.EqualFold(filepath.VolumeName(staged.Path), "D:") {
		t.Fatal("staging did not stay on D:")
	}
}
