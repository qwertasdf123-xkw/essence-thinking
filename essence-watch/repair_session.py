"""Preview or copy-repair a single closed DSH v4 JSONL log. Never edits the input."""
import argparse
import json
import os
from pathlib import Path
import sys
import uuid


def codec():
    try:
        from compression import zstd
    except ImportError:
        raise ValueError("Zstd 恢复工具需要 Python 3.14+，不影响日常使用") from None
    return zstd


def lines(path):
    if path.suffix=='.zstd':
        with codec().open(path,'rb') as stream:
            yield from stream
    else:
        with path.open('rb') as stream:
            yield from stream


def rows(path, report):
    last=-1
    for i,line in enumerate(lines(path)):
        if not line.endswith(b'\n'):
            raise ValueError('末尾不完整，拒绝重写')
        event=json.loads(line)
        if not isinstance(event,dict):
            raise ValueError('事件格式异常')
        kind=event.get('type')
        if i==0:
            if kind!='session' or event.get('version')!=4 or not event.get('id'):
                raise ValueError('仅支持有 ID 的 v4 JSONL 会话')
        else:
            if event.get('seq')!=last+1:
                raise ValueError('事件序号不连续')
            last+=1
            if kind in ('user/message','assistant/message','developer/message','system/message','tool/result'):
                data=event.get('data') or {}
                m=data if kind=='user/message' else data.get('message')
                if not isinstance(m,dict):
                    raise ValueError(f'事件 {last} 消息结构异常')
                if not isinstance(m.get('id'),str) or not m.get('id'):
                    if (kind!='user/message' or m.get('role')!='user' or
                            (m.get('source') or {}).get('kind')!='essence-watch' or
                            not isinstance(m.get('content'),list) or m.get('id') not in (None,'')):
                        raise ValueError(f'事件 {last} 缺失或损坏的 ID 不属于可修复的插件消息')
                    report.append(last)
                    m['id']=str(uuid.uuid4())
                    line=(json.dumps(event,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode()
        yield line
    if last<0:
        raise ValueError('没有事件')


def repair(src,dest=None):
    if src.suffix not in ('.jsonl','.zstd') or src.is_symlink() or not src.is_file():
        raise ValueError('需要普通 .jsonl 或 .jsonl.zstd 文件')
    before=src.stat()
    hits=[]
    for _ in rows(src,hits):
        pass
    if dest is None or not hits:
        return hits
    if dest.suffix!=src.suffix:
        raise ValueError('副本与原文件扩展名必须一致')
    written=[]
    with dest.open('xb') as out:
        try:
            if os.name!='nt':
                os.fchmod(out.fileno(),0o600)
            pack=codec().compress if src.suffix=='.zstd' else lambda b:b
            for line in rows(src,written):
                out.write(pack(line))
            out.flush()
            os.fsync(out.fileno())
            now=src.stat()
            if hits!=written or (before.st_size,before.st_mtime_ns)!=(now.st_size,now.st_mtime_ns):
                raise ValueError('源会话有变动，请关闭 DSH 后重试')
            verify=[]
            for _ in rows(dest,verify):
                pass
            if verify:
                raise ValueError('副本校验失败')
        except BaseException:
            out.close()
            dest.unlink(missing_ok=True)
            raise
    return hits


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session',type=Path)
    parser.add_argument('--output',type=Path,help='新建副本，不覆盖已有路径')
    a=parser.parse_args()
    try:
        hits=repair(a.session,a.output)
    except Exception as exc:
        print(str(exc) if type(exc) is ValueError else type(exc).__name__+'：无法处理，请检查格式、完整性或输出路径',file=sys.stderr)
        sys.exit(2)
    print('已生成副本' if hits and a.output else '只读检查，未写入',len(hits),'条插件消息',hits[:20])
