//go:build !windows

package main

import "fmt"

type stagedNative struct {
	Path, SHA string
	Size      int
}

func (*stagedNative) Close() {}
func stageNative(string, string) (*stagedNative, error) {
	return nil, fmt.Errorf("this verified replay supports Windows only")
}
