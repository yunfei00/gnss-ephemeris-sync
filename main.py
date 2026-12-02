import argparse
from app.sync import sync
from app.config import Settings

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--reprocess")
    parser.add_argument("--url")
    parser.add_argument("--directory")
    args = parser.parse_args()
    if args.reprocess:
        from app.sync import reprocess
        print(reprocess(args.directory or Settings.load().directory, args.reprocess))
        return 0
    if not args.once and not args.url and not args.directory:
        from app.gui import run_gui
        return run_gui()
    settings = Settings.load()
    url = args.url or settings.url
    if not url:
        parser.error("Configure a navigation file URL first")
    print(sync(args.directory or settings.directory, url, settings.tls_verify(), settings=settings))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
