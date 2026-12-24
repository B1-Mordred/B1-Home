"""Isolated test child. Import the runner and set hard limits before touching project code."""
import ctypes
import errno
import importlib.abc
import importlib.util
import io
import json
import os
import resource
import sys
import unittest
# Common stdlib dependencies are loaded before filesystem access ends.
import collections, dataclasses, datetime, decimal, fractions, functools, itertools, math, random, re, statistics, typing


def restrict():
    for resource_id,limit in [(resource.RLIMIT_AS,256*1024**2),(resource.RLIMIT_CPU,6),
                              (resource.RLIMIT_FSIZE,64000),(resource.RLIMIT_CORE,0)]:
        resource.setrlimit(resource_id,(limit,limit))
    lib=ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p]
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    lib.seccomp_load.argtypes=[ctypes.c_void_p]
    if ctypes.CDLL(None).prctl(38,1,0,0,0):
        raise SystemExit(90)
    ctx=lib.seccomp_init(0x00050000 | errno.EPERM)
    if not ctx:
        raise SystemExit(91)
    for name in ("write","exit","exit_group","brk","mmap","munmap","mremap","madvise","futex",
                 "getpid","gettid","clock_gettime","getrandom","rt_sigreturn","restart_syscall","close"):
        nr=lib.seccomp_syscall_resolve_name(name.encode())
        if nr<0 or lib.seccomp_rule_add(ctx,0x7fff0000,nr,0):
            raise SystemExit(92)
    if lib.seccomp_load(ctx):
        raise SystemExit(93)


class Sources(importlib.abc.MetaPathFinder,importlib.abc.Loader):
    def __init__(self,src):
        self.src=src

    def find_spec(self,fullname,path=None,target=None):
        if fullname in self.src or any(n.startswith(fullname+".") for n in self.src):
            return importlib.util.spec_from_loader(fullname,self,is_package=any(
                        n.startswith(fullname+".") for n in self.src))

    def exec_module(self,mod):
        mod.__file__=mod.__name__.replace(".","/")+".py"
        exec(self.src.get(mod.__name__,""),mod.__dict__)


def main():
    payload=json.load(sys.stdin)
    restrict()
    src={}
    tests=[]
    for path,text in payload.items():
        name=path[:-3].replace("/",".").removesuffix(".__init__")
        if name in src or name.split(".")[0] in sys.modules:
            raise ValueError()
        src[name]=compile(text,path,"exec",dont_inherit=True)
        if name.split(".")[-1].startswith("test_"):
            tests.append(name)
    sys.meta_path[:]=[Sources(src)]
    sys.path[:]=[]
    stream=io.StringIO()
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(
            __import__(name,fromlist=["*"])) for name in tests)
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    print(stream.getvalue()[:10000],flush=True)
    return 0 if result.testsRun>len(result.skipped) and result.wasSuccessful() else 1


if __name__=="__main__":
    sys.exit(main())
