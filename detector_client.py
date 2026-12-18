import json
import select
import subprocess
from pathlib import Path
from contextlib import contextmanager

class DetectorError(RuntimeError):
    """Fatal session failure; the trial must not reuse this session."""

@contextmanager
def detector_session(enabled):
    if not enabled:
        yield None
        return

    root = Path(__file__).resolve().parent

    proc = subprocess.Popen(
        [
            str(root / ".venv-ml/bin/python"),
            str(root / "detector_worker.py")
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1
    )

    failed = False

    def receive(timeout):
        readable, _, _ = select.select(
            [proc.stdout], [], [], timeout
        )

        if not readable:
            raise DetectorError("Detector response timeout")

        line = proc.stdout.readline()

        if not line:
            raise DetectorError("Detector process stopped")

        response = json.loads(line)

        if "error" in response:
            raise DetectorError(response["error"])

        return response

    try:
        ready = receive(30)

        if not ready.get("ready"):
            raise RuntimeError("Detector initialization failed")

        def predict(values):
            nonlocal failed
            if failed:
                raise DetectorError("Detector session invalidated")
            try:
                proc.stdin.write(json.dumps(values) + "\n")
                proc.stdin.flush()
                response = receive(5)
                if response.get('prediction') not in (0, 1) or 'attackScore' not in response:
                    raise DetectorError('Invalid detector response')
                return response
            except Exception as exc:
                failed = True
                proc.kill()
                proc.wait()
                raise DetectorError(str(exc)) from exc

        yield predict

    finally:
        proc.stdin.close()

        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

        proc.stdout.close()

