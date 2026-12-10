"""Collect public OKX candles for the fixed, offline guard replay."""
import argparse
import concurrent.futures as f
import gzip
import json
import pathlib
import time
import urllib.parse
import urllib.request

from guarded_holdout import BAR_NAMES, END, START, screen

URL = 'https://www.okx.com/api/v5/market/history-candles'


def fetch(root, job):
    pair,tf,secs=job
    target=START-236*secs
    cursor=(END+1800)*1000
    pages=[]
    error=None
    for _ in range(25):
        url=URL+'?'+urllib.parse.urlencode(dict(instId=pair,bar=tf,after=cursor,limit=300))
        for attempt in range(4):
            try:
                req=urllib.request.Request(url,headers={'Accept':'application/json','User-Agent':'market-lab-historical-replay/1'})
                with urllib.request.urlopen(req,timeout=12) as res: reply=json.load(res)
                if reply.get('code')!='0': raise ValueError(f"{reply.get('code')}: {reply.get('msg')}")
                break
            except Exception as exc:
                error=str(exc)
                time.sleep(1+attempt)
        else:
            break
        error=None
        rows=reply['data']
        pages.append({'url':url,'response':reply})
        if not rows: break
        nxt=min(int(a[0]) for a in rows)
        if nxt>=cursor:
            error='non-progressing cursor'
            break
        cursor=nxt
        if cursor<=target*1000: break
    file=root/f'{pair}__{tf}.json.gz'
    with gzip.open(file,'wt') as out: json.dump({'pair':pair,'bar':tf,'pages':pages,'error':error},out)
    return pair,tf,sum(len(p['response']['data']) for p in pages),error

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=pathlib.Path)
    args = parser.parse_args()
    args.archive.mkdir(parents=True, exist_ok=True)
    jobs = [(f'{coin}-USDT', BAR_NAMES[tf], seconds)
            for coin in screen.COINS for tf, seconds in screen.FRAMES.items()]
    jobs += [('BTC-USDT', '4H', 14400)] + [(c+'-BTC', '4H', 14400) for c in screen.COINS]
    with f.ThreadPoolExecutor(5) as pool:
        for done in f.as_completed([pool.submit(fetch, args.archive, job) for job in jobs]):
            print(done.result(), flush=True)


if __name__ == '__main__':
    main()
