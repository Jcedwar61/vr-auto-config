import sys

if __name__ == "__main__":
    if "--selftest" in sys.argv:  # no window: copies your config files, tests every preset, writes a report
        from vrautoconfig.selftest import main as selftest
        sys.exit(selftest())
    from vrautoconfig.gui import main
    sys.exit(main())
