import sys
from mocap_core.cli import main
sys.exit(main(["doctor", *sys.argv[1:]]))
