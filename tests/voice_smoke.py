"""Exercise microphone silence detection with a synthetic audio stream."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import argparse
import base64
from playwright.sync_api import sync_playwright


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--edge",action="store_true")
    args=parser.parse_args()
    folder=Path(__file__).resolve().parents[1]/"components"/"voice_recorder"
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(QuietHandler,directory=str(folder)))
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        with sync_playwright() as p:
            options={"headless":True}
            if args.edge:
                options["executable_path"]=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
            browser=p.chromium.launch(**options)
            page=browser.new_page()
            page.add_init_script("""() => {}""")
            page.goto(f"http://localhost:{server.server_port}")
            page.evaluate("""() => {
              window.turn=null;
              window.addEventListener('message', e => {
                if(e.data?.type==='streamlit:setComponentValue') window.turn=e.data.value;
              });
              navigator.mediaDevices.getUserMedia=async () => {
                const ctx=new AudioContext(), oscillator=ctx.createOscillator();
                const gain=ctx.createGain(), destination=ctx.createMediaStreamDestination();
                gain.gain.value=0.1;
                oscillator.connect(gain); gain.connect(destination);
                oscillator.start(); gain.gain.setValueAtTime(0,ctx.currentTime+0.7);
                await ctx.resume();
                window.testAudioContext=ctx;
                return destination.stream;
              };
            }""")
            page.get_by_role("button",name="Start voice recording").click()
            page.wait_for_function("window.turn !== null",timeout=10000)
            turn=page.evaluate("window.turn")
            audio=base64.b64decode(turn["audio"])
            assert turn["mime"]=="audio/wav" and audio[:4]==b"RIFF" and audio[8:12]==b"WAVE"
            browser.close()
        print("Microphone start, silence detection and WAV submission passed.")
    finally:
        server.shutdown()
        server.server_close()


if __name__=="__main__":
    main()
