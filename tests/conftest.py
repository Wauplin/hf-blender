import os

# Before numpy is imported: the threads of its linear algebra fight for the cores, and make the audio tests much slower.
for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(name, "1")
