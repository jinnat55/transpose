"""Build the demo video: Kokoro TTS voiceover + Playwright screen capture + ffmpeg.

Needs (not part of the project's runtime): pip install kokoro-onnx soundfile playwright; ffmpeg;
model files kokoro-v1.0.onnx + voices-v1.0.bin from the kokoro-onnx GitHub release.
Run with the web app already serving on 127.0.0.1:8765.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import soundfile as sf
from kokoro_onnx import Kokoro
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/vid")
MODEL, VOICES = OUT / "kokoro.onnx", OUT / "voices.bin"
W, H = 1600, 900
URL = "http://127.0.0.1:8765"

SEGMENTS = [
    ("title", "Every chess player has holes in their opening repertoire. Transpose finds them, as a graph, in a single Relate file."),
    ("overview", "Here is a Queen's Gambit repertoire for White. Forty-nine lines. Against everyone in the data, eighty-nine percent of games leave it at a position nobody prepared."),
    ("opponent", "Now prepare for one opponent. Pick a real player from the data, and a single hole takes eighty-four percent of his games: the King's Indian, one d four, knight f six, two c four, g six."),
    ("whatif", "Add a reply, and Relate audits it inside a transaction, shows the gain, then rolls it back. Your saved repertoire is never touched."),
    ("transpose", "The key idea is transpositions. Players reach this position by one d four d five two c four e six, or by one d four e six first. A move-order reader calls that a hole. In Relate both paths merge into one node, so it is covered."),
    ("results", "Does merging help? On held-out games, it finds statistics for twice as many positions deep in the opening, and predicts the next move nine points more often."),
    ("close", "It is also an M C P server, so an agent can audit a repertoire for you. Transpose. One Relate file, open source, no keys."),
]

SLIDE_CSS = """<style>*{box-sizing:border-box}body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;background:radial-gradient(900px 500px at 10% -10%,#16315a88,transparent),radial-gradient(800px 600px at 100% 0,#2a1f6a66,transparent),#070b14;color:#e7ecf7;font-family:Inter,system-ui,sans-serif;text-align:center}
h1{font-size:92px;margin:0;letter-spacing:1px;background:linear-gradient(135deg,#7cf5d0,#6c8cff);-webkit-background-clip:text;color:transparent}p{font-size:30px;color:#9fb0cf;margin:14px 0}
.big{font-size:150px;font-weight:800;background:linear-gradient(135deg,#7cf5d0,#6c8cff);-webkit-background-clip:text;color:transparent;line-height:1}.row{display:flex;gap:60px;justify-content:center;margin-top:40px}.c{border:1px solid #1d2a44;border-radius:20px;padding:26px 40px;background:#0e1524cc}.c b{display:block;font-size:54px;color:#7cf5d0}.c span{font-size:22px;color:#9fb0cf}</style>"""
SLIDES = {
    "title": SLIDE_CSS + "<body><div><h1>Transpose</h1><p>Audit your opening repertoire as a graph</p><p style='font-size:22px'>Built on Relate, Neo4j's embedded graph database</p></div></body>",
    "results": SLIDE_CSS + "<body><div><p style='font-size:26px'>Held-out test: 172,651 unseen games</p><div class='big'>+9.3 pts</div><p>next-move accuracy at plies 10 to 14 (95% CI 9.2 to 9.4)</p><div class='row'><div class='c'><b>31% → 52%</b><span>positions with statistics</span></div><div class='c'><b>0 → 5 pts</b><span>false alarms removed, by opening</span></div><div class='c'><b>12 ms</b><span>all move orders into a position</span></div></div></div></body>",
    "close": SLIDE_CSS + "<body><div><h1>Transpose</h1><p>One Relate file · Cypher · vector · full-text · transactions · MCP</p><p style='font-size:22px'>Open source · Apache-2.0 · runs with no keys</p></div></body>",
}


def tts():
    k = Kokoro(str(MODEL), str(VOICES))
    durs = []
    for i, (name, text) in enumerate(SEGMENTS):
        s, sr = k.create(text, voice="af_heart", speed=0.97, lang="en-us")
        sf.write(OUT / f"seg{i}.wav", s, sr)
        durs.append(len(s) / sr)
    (OUT / "durs.json").write_text(json.dumps(durs))
    return durs


def record(durs):
    marks = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": W, "height": H}, record_video_dir=str(OUT / "raw"), record_video_size={"width": W, "height": H})
        pg = ctx.new_page()
        t_start = time.monotonic()
        pg.goto(URL)
        pg.wait_for_selector(".hole")
        pg.wait_for_timeout(800)

        def seg(i, fn):
            t0 = time.monotonic()
            marks.append(t0 - t_start)
            fn()
            rest = durs[i] + 0.45 - (time.monotonic() - t0)
            if rest > 0:
                pg.wait_for_timeout(int(rest * 1000))

        def slide(key):
            pg.set_content(SLIDES[key])

        def overview():
            pg.goto(URL); pg.wait_for_selector(".hole")
            pg.wait_for_timeout(2500)
            pg.hover("#cards .kpi >> nth=0"); pg.wait_for_timeout(1200)
            pg.hover("#chart")

        def opponent():
            pg.evaluate("window.scrollTo({top:0})")
            pg.select_option("#opp", "Nikvol"); pg.wait_for_timeout(500)
            pg.click("#run"); pg.wait_for_timeout(1800)
            pg.hover("#holes .hole >> nth=0"); pg.wait_for_timeout(700)
            pg.click("#holes .hole >> nth=0")

        def whatif():
            pg.fill("#wline", "1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6 5. Nf3 O-O")
            pg.wait_for_timeout(900)
            pg.click("#wbtn")
            pg.wait_for_function("document.querySelector('#wres').innerText.includes('rolled back')", timeout=60000)

        def transpose():
            pg.select_option("#opp", ""); pg.click("#run"); pg.wait_for_timeout(1500)
            pg.evaluate("document.querySelector('#rescued').scrollIntoView({behavior:'smooth',block:'center'})")
            pg.wait_for_timeout(1200)
            pg.click("#rescued .hole >> nth=0")
            pg.wait_for_timeout(1800)
            pg.evaluate("document.querySelector('.side').scrollTo({top: 360, behavior:'smooth'})")
            pg.wait_for_timeout(2500)
            pg.evaluate("document.querySelector('.side').scrollTo({top: 900, behavior:'smooth'})")

        seg(0, lambda: slide("title"))
        seg(1, overview)
        seg(2, opponent)
        seg(3, whatif)
        seg(4, transpose)
        seg(5, lambda: slide("results"))
        seg(6, lambda: slide("close"))
        pg.wait_for_timeout(800)
        ctx.close(); b.close()
    return marks


def _ts(t):
    h, r = divmod(t, 3600)
    m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"


def assemble(durs, marks):
    raw = sorted((OUT / "raw").glob("*.webm"))[-1]
    # audio track: each segment starts at its mark (relative to video start); video starts at 0 incl. load time
    inputs, filt, labels = [], [], []
    for i, m in enumerate(marks):
        inputs += ["-i", str(OUT / f"seg{i}.wav")]
        filt.append(f"[{i + 1}:a]adelay={int(m * 1000)}|{int(m * 1000)}[a{i}]")
        labels.append(f"[a{i}]")
    mix = ";".join(filt) + ";" + "".join(labels) + f"amix=inputs={len(marks)}:normalize=0,volume=1.0[aout]"
    start = marks[0]
    srt = []
    n = 1
    for i, (m, d) in enumerate(zip(marks, durs)):
        sents = [s.strip() for s in SEGMENTS[i][1].replace(". ", ".|").split("|") if s.strip()]
        total = sum(len(s) for s in sents)
        t = m
        for s in sents:
            dt = d * len(s) / total
            srt.append(f"{n}\n{_ts(t)} --> {_ts(t + dt)}\n{s}\n")
            n += 1
            t += dt
    (OUT / "captions.srt").write_text("\n".join(srt))
    style = "FontName=Inter,FontSize=10,PrimaryColour=&H00FFFFFF,OutlineColour=&H99000000,BorderStyle=1,Outline=1,Shadow=0,MarginV=8"
    cmd = ["ffmpeg", "-y", "-i", str(raw), *inputs, "-filter_complex", f"[0:v]subtitles={OUT / 'captions.srt'}:force_style='{style}'[v];" + mix, "-map", "[v]", "-map", "[aout]",
           "-ss", f"{max(start - 0.3, 0):.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", str(OUT / "transpose-demo.mp4")]
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    d = tts()
    print("durations", [round(x, 1) for x in d], "total", round(sum(d) + 0.45 * len(d), 1))
    m = record(d)
    print("marks", [round(x, 1) for x in m])
    assemble(d, m)
