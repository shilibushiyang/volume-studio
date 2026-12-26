import sys
import warnings

warnings.filterwarnings("ignore")


def main() -> None:
    if "--self-test" in sys.argv or "--engine-test" in sys.argv:
        out_path = None
        for i, arg in enumerate(sys.argv):
            if arg == "--self-test-out" and i + 1 < len(sys.argv):
                out_path = sys.argv[i + 1]
        from vs_selftest import run_engine_test, run_selftest
        if "--engine-test" in sys.argv:
            raise SystemExit(run_engine_test(out_path))
        raise SystemExit(run_selftest(out_path))

    from app import run_app
    run_app()


if __name__ == "__main__":
    main()