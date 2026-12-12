#!/usr/bin/env bash
# YOU run this (ptrace attach, may need sudo or kernel.yama.ptrace_scope=0). Not started by the monitor.
# Usage: collectors/strace.sh <claude pid>   -> appends file and exec events to the spool
set -eu
pid=${1:?claude pid}; log="${BENTHAM_SPOOL:-${XDG_DATA_HOME:-$HOME/.local/share}/bentham/spool.jsonl}"
strace -f -qq -ttt -s 200 -e trace=openat,execve,unlink,unlinkat,rename,renameat2 -p "$pid" 2>&1 \
 | awk -v log="$log" '/O_WRONLY|O_RDWR|O_CREAT|execve|unlink|rename/ && !/ENOENT/ { match($0,/[0-9]+\.[0-9]+/); ts=substr($0,RSTART,RLENGTH)*1000; gsub(/\\/,"\\\\"); gsub(/"/,"\\\""); printf "{\"t\":%d,\"src\":\"strace\",\"line\":\"%s\"}\n", ts, substr($0,1,300) >> log; fflush(log) }'
