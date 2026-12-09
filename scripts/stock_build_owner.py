#!/usr/bin/env python3
"""One supervised fresh stock SDK build and owner finalization. No native launch."""
import argparse, json, os, shlex, subprocess, sys, time
from pathlib import Path
import learner_lab as lab
import stock_lease as lease
import stock_provenance as provenance
ROOT=Path(__file__).resolve().parents[1]
CAPS={'cpu.max':'100000 100000','memory.max':'2147483648','memory.swap.max':'0'}
def no_qemu():
 # Include absolute executable paths; do not mistake the diagnostic shell for QEMU.
 return subprocess.run(['pgrep','-f',r'^(/[^ ]*/)?qemu-system-'],capture_output=True).returncode==1

def run(controller, case, environment):
 raise ValueError("retired EDU SDK guest dispatch; no guarded SDK owner is implemented")

def finalize(case,owner):
 (case/'sdk-control/STOP').write_text('stock build complete')
 owner.wait(timeout=190)
 sdk=json.loads((case/'sdk-control/sdk-owner.json').read_text())
 if sdk.get('status')!='REQUESTED_STOP' or sdk.get('stopped_reaped') is not True or sdk.get('caps')!=CAPS or sdk.get('shutdown_resource_breach') or not no_qemu(): raise ValueError('SDK cleanup/caps failed')
 if not lease.queue_clear(case.parent.parent): raise ValueError('queue changed before finalization; preserve original requests')
 stock=case/'stock';m=provenance.verify(stock,False)
 # This private receipt is trusted only through the separately returned digest.
 r=dict(kind='edu-independent-stock-owner-v1',build_sha256=lab.sha(stock/'stock-build.json'),stock=str(stock),builder_sha256=lab.sha(provenance.__file__),caps=CAPS,stopped_reaped=True,queue_clear=True,foreign_qemu=0)
 (stock/'stock-owner.json').write_text(json.dumps(r,indent=2)+'\n')
 digest=lab.sha(stock/'stock-owner.json');provenance.verify(stock,owner_sha256=digest)
 print('STOCK_OWNER_SHA256='+digest,flush=True)
 return digest

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--controller',required=True);p.add_argument('--case',required=True);p.add_argument('--environment',default='/home/qnx/qnx800/qnxsdp-env.sh');a=p.parse_args()
 try: run(a.controller,a.case,a.environment);return 0
 except (ValueError,OSError,subprocess.SubprocessError) as e: print('BLOCKED:',e,file=sys.stderr);return 2
if __name__=='__main__':sys.exit(main())
