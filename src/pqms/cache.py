"""Filesystem cache accounting and safe eviction policy.

For a HARD limit use a separately quota-limited RAM disk/tmpfs. Python
accounting is advisory and cannot constrain FFmpeg/yt-dlp in-flight writes.
"""
from __future__ import annotations
from pathlib import Path
import shutil


def tree_bytes(path: Path) -> int:
    path = Path(path)
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file())


def usage(root: Path, limit: int) -> dict:
    root=Path(root)
    used=tree_bytes(root)
    disk=shutil.disk_usage(root)
    return {'used_bytes':used,'limit_bytes':limit,'remaining_budget_bytes':max(0,limit-used),
            'filesystem_free_bytes':disk.free,'over_budget':used>limit}


def eviction_candidates(items, order, current=None, selected=None):
    """Only completed, non-playing, non-selected items are evictable.

    Non-queue titles first, then titles farthest back in the queue.
    """
    candidates=[x for x in items.values()
                if x.state=='READY_FULL' and x.ident not in (current,selected)]
    return sorted(candidates,key=lambda x:(x.ident not in order,
                                           order.index(x.ident) if x.ident in order else 0),reverse=True)


def evict_to_budget(root, limit, items, order, current=None, selected=None):
    removed=[]
    for item in eviction_candidates(items,order,current,selected):
        if tree_bytes(root)<=limit:break
        if item.folder and Path(item.folder).is_dir():
            shutil.rmtree(item.folder)
        item.segments=[];item.bytes=0;item.prepared_seconds=0
        item.complete=False;item.state='EVICTED'
        removed.append(item.ident)
    return removed
