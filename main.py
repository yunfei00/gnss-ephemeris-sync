import argparse
from app.sync import sync

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--directory", required=True)
    args = parser.parse_args()
    print(sync(args.directory, args.url))

if __name__ == "__main__":
    main()
