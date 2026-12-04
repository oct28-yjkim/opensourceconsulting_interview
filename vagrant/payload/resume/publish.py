"""Explicit administrator operation; normal installation never replaces content."""
import argparse

from install import seed_content
from verify import main as verify

parser=argparse.ArgumentParser(description='Back up the current resume and publish private HTML/PDF content')
parser.add_argument('--replace',action='store_true',required=True,
                    help='Explicitly replace the existing Ceph file; preserve a private backup')
parser.parse_args()
seed_content(replace=True)
verify()
