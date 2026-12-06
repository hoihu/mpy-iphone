# Stitch the per-device signature blob from Apple's TSS response (SBL1-Blob,
# saved by tools/modem/bbticket.py) into sbl1.mbn. Apple ships sbl1 with a
# placeholder at its end that starts with "personalization starts here" and is
# exactly as long as the blob: personalization data (with BbSNUM), signature
# and certificate chain. Without it the boot ROM loads sbl1 and the modem
# stays silent. The unsigned original is kept as sbl1.mbn.orig.
#
#   micropython personalize.py sbl1.mbn sbl1.blob
import os
import sys

MARK = b"personalization starts here"
mbn, blob_path = sys.argv[1], sys.argv[2]
orig = mbn + ".orig"
blob = open(blob_path, "rb").read()
try:
    os.stat(orig)
except OSError:
    os.rename(mbn, orig)
data = bytearray(open(orig, "rb").read())
at = len(data) - len(blob)
if data[at:at + len(MARK)] != MARK:
    print("personalize: no placeholder at %d in %s" % (at, orig))
    sys.exit(1)
data[at:] = blob
with open(mbn, "wb") as f:
    f.write(data)
print("personalize: %s signed for this modem (%d bytes)" % (mbn, len(blob)))
