"""Run the existing multilingual browser suite on a disposable Phase 2 instance."""

import os
import subprocess

from benchmark_nfr import preview
from check_r4 import connection_url
from runtime import ROOT, configure_isolated_app, disposable_database, serve_api


def main():
    receipt = ROOT / ".local" / "nfr" / "ocr-benchmark" / "synthetic-dataset" / "evidence" / "upi-sample-01.png"
    if not receipt.is_file():
        raise RuntimeError("Run the Phase 2 integration tests to generate the synthetic receipt first.")
    with disposable_database(connection_url()) as database:
        configure_isolated_app(database)
        import main as backend

        with serve_api(backend.app) as api_url, preview(api_url) as web_url:
            subprocess.run(["node", "frontend/check-r5.mjs"], cwd=ROOT, check=True, env={
                **os.environ, "FINTRACE_TEST_WEB": web_url, "FINTRACE_TEST_RECEIPT": str(receipt),
            })


if __name__ == "__main__":
    main()
