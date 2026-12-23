# Runs in a job (cpu-performance, 6 min): compiles Cycles CUDA kernels for A100 (sm_80) and H200 (sm_90), which Blender does not ship.
# Without them the driver compiles the kernel from PTX for 4 to 5+ minutes in every new job.
set -e; pip3 -q install nvidia-cuda-nvcc 2>/dev/null || python3 -m pip install -q --target /tmp/nv nvidia-cuda-nvcc
P=$(find / -name ptxas -type f 2>/dev/null | head -1); echo $P; $P --version | tail -2
cd /opt/blender/current/scripts/addons_core/cycles/lib; ls -la | grep -v gfx
python3 -c "
import compression.zstd" 2>/dev/null || python3 -m pip install -q zstandard
python3 - <<'P'
import zstandard; open('/tmp/k.ptx','wb').write(zstandard.ZstdDecompressor().decompressobj().decompress(open('kernel_compute_75.ptx.zst','rb').read()))
P
grep -E '^\.(version|target|address)' /tmp/k.ptx; ls -la /tmp/k.ptx
for a in 80 90; do ( s=$(date +%s); $P --gpu-name sm_$a -O3 /tmp/k.ptx -o /tmp/kernel_sm_$a.cubin; echo sm_$a $(( $(date +%s)-s )) s $(stat -c %s /tmp/kernel_sm_$a.cubin); python3 -c "
import zstandard; d=zstandard.ZstdCompressor(level=19).compress(open('/tmp/kernel_sm_$a.cubin','rb').read()); open('/b/_bench/runtime/kernel_sm_$a.cubin.zst','wb').write(d); print(len(d))" ) & done; mkdir -p /b/_bench/runtime; wait; ls -la /b/_bench/runtime
