"""Pinned ACE-Step right-outpainting geometry; no model inference or network."""
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import time

PIN = 'ca1e85fe9430179831e6bc6be790c332190a3866'
BLOBS = {'padding_utils': '7d95e4f2eb2593a8b3eecab4f52f7fb9b1ef925d',
         'conditioning_masks': '7973c6a4285af2f072506d3673e0edff547d24ac'}
RATE, LATENT, CONTEXT = 48000, 1920, 5 * 48000


def load_exact(root, name):
    p = root / (name + '.py')
    data = p.read_bytes()
    sha = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
    if sha != BLOBS[name]:
        raise ValueError(f'Unreviewed ACE-Step source: {p} ({sha})')
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def plan_end(new_frames):
    """Use a complete 40 ms latent cell and keep the total window 10–120 s."""
    if type(new_frames) is not int or not 1 <= new_frames <= 115 * RATE:
        raise ValueError('New content must occupy 1 frame through 115 seconds.')
    end_latent = max(250, (CONTEXT + new_frames + LATENT - 1) // LATENT)
    end = end_latent * LATENT / RATE
    # The pinned upstream floors both seconds-to-frame and seconds-to-latent
    # calculations. Bias a representationally low float by one ULP only.
    if (int((end - 5) * RATE) < end_latent * LATENT - CONTEXT or
            int(end * RATE // LATENT) < end_latent):
        end = math.nextafter(end, math.inf)
    assert int((end - 5) * RATE) == end_latent * LATENT - CONTEXT
    assert int(end * RATE // LATENT) == end_latent
    return end, end_latent


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--upstream-dir', type=Path, required=True)
    ap.add_argument('--report', type=Path, required=True)
    args = ap.parse_args()
    os.environ['OMP_NUM_THREADS'] = '2'
    os.environ['MKL_NUM_THREADS'] = '2'
    import torch
    torch.set_num_threads(2)
    padding = load_exact(args.upstream_dir, 'padding_utils')
    masks = load_exact(args.upstream_dir, 'conditioning_masks')

    class Host(padding.PaddingMixin, masks.ConditioningMaskMixin):
        device, sample_rate = 'cpu', RATE

        def create_target_wavs(self, duration):
            raise AssertionError('Unexpected fallback to unconditioned generation')

    host = Host()
    source = torch.arange(CONTEXT, dtype=torch.float32).remainder(251).div(251)
    source = torch.stack([source, source.neg()])
    initial = source.clone()
    start = time.monotonic()
    results = []
    # Actual upstream reproduction, rather than a reimplementation of its math.
    a, b, target = host.prepare_padding_info(1, source, None, 5.0, 10.04,
                                              True, False, False, True)
    naive_frames = target.shape[-1]
    naive_cells = int(b[0] * RATE // LATENT)
    assert naive_frames == 481919 and naive_cells == 250
    del target
    naive_bad = 0
    for n in range(250, 3001):
        end = n / 25
        naive_bad += (int((end - 5) * RATE) != n * LATENT - CONTEXT or
                      int(end * RATE // LATENT) != n)
        checked, cell = plan_end(n * LATENT - CONTEXT)
        assert cell == n and checked <= 120
    assert naive_bad == 251
    lengths = [1, 1919, 1920, 1921, 5 * RATE, 5 * RATE + 1, 241920,
               10 * RATE, 25 * RATE, 30 * RATE, 60 * RATE, 115 * RATE]
    for count in lengths:
        end, cells = plan_end(count)
        a, b, target = host.prepare_padding_info(1, source, None, 5.0, end,
                                                  True, False, False, True)
        assert target.shape == (1, 2, cells * LATENT)
        assert torch.equal(target[0, :, :CONTEXT], initial)
        assert torch.count_nonzero(target[0, :, CONTEXT:]).item() == 0
        assert target.shape[-1] - CONTEXT >= count
        latent = torch.arange(cells * 4, dtype=torch.float32).reshape(1, cells, 4) + 1
        silence = torch.zeros(cells, 4)
        cm, spans, cover, cond, mask = host._build_chunk_masks_and_src_latents(
            1, cells, ['instrumental'], [None], target, latent, a, b, silence,
            chunk_mask_modes=['explicit'], task_type='repaint')
        assert spans == [('repainting', 125, cells)] and not cover.item()
        assert not cm[0, :125].any() and cm[0, 125:].all()
        assert torch.equal(cm, mask)
        assert torch.equal(cond[0, :125], latent[0, :125])
        assert torch.count_nonzero(cond[0, 125:]).item() == 0
        assert torch.equal(source, initial)
        results.append({'new_frames': count, 'window_frames': target.shape[-1],
                        'masked_cells': cells - 125, 'status': 'PASS'})
        del target, latent, silence, cm, cond, mask
    for invalid in [0, -1, 115 * RATE + 1, True, 1.5]:
        try:
            plan_end(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f'Invalid request accepted: {invalid}')
    peak = None
    if os.name == 'posix':
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report = {'pin': PIN, 'source_blobs': BLOBS, 'torch': torch.__version__,
              'threads': torch.get_num_threads(), 'status': 'PASS',
              'raw_counterexample': {'end_seconds': 10.04, 'actual_frames': naive_frames,
                                     'expected_frames': 481920, 'actual_end_cell': naive_cells,
                                     'expected_end_cell': 251},
              'arithmetic_cases': 2751, 'naive_mismatches': naive_bad,
              'tensor_cases': results, 'invalid_cases': 5,
              'elapsed_s': round(time.monotonic() - start, 3), 'peak_rss_native_units': peak,
              'inference': 'NOT_RUN', 'latents': 'synthetic', 'listening': 'NOT_RUN'}
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
