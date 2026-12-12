"""別々のプロセスが同じホストを読むときも、合わせて0.5回/秒以下に保つ（ops/rules.md）。
ホストごとに「最後に読んだ時刻」をファイルに置き、mkdir を鍵にして順番を守る。"""
import os, time
D = "results/locks"


def wait(host, gap=2.0):
    os.makedirs(D, exist_ok=True)
    k = os.path.join(D, host + ".lock"); s = os.path.join(D, host + ".t")
    t0 = time.time()
    while True:
        try:
            os.mkdir(k); break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(k) > 60: os.rmdir(k)  # 落ちたプロセスの鍵
            except OSError: pass
            time.sleep(0.2)
    try:
        try: last = float(open(s).read())
        except Exception: last = 0
        dt = time.time() - last
        if dt < gap: time.sleep(gap - dt)
        open(s, "w").write(str(time.time()))
    finally:
        os.rmdir(k)
