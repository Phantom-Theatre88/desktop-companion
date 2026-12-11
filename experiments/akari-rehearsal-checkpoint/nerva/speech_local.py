"""Mac-only Japanese TTS and approximate visemes measured on the resulting PCM."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import wave

VISEMES = ('aa', 'ih', 'ou', 'ee', 'oh')
RATE = {'gentle': 155, 'neutral': 170, 'bright': 184}
MAX_CHARS = 210
HOP = 220
WINDOW = 882


def _say(folder, text, speed, name):
    wav = folder / (name + '.wav')
    script = folder / (name + '.txt')
    script.write_text(text, encoding='utf-8')
    try:
        subprocess.run(['/usr/bin/say', '-v', 'Kyoko', '-r', str(speed),
                        '-o', str(wav), '--data-format=LEI16@22050', '-f', str(script)],
                       timeout=5, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    finally:
        script.unlink(missing_ok=True)
    return wav


def _frames(path):
    import numpy as np
    with wave.open(str(path), 'rb') as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (22050, 1, 2):
            raise ValueError('unexpected TTS PCM format')
        x = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(float)/32768.
    if not len(x):
        raise ValueError('empty TTS audio')
    padded = np.pad(x, (WINDOW//2, WINDOW))
    y = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)[::HOP][:len(x)//HOP+1]
    rms = np.sqrt((y*y).mean(axis=1))
    # Smooth spectral envelope across individual pitch harmonics. Unvoiced
    # consonants are gated using normalized autocorrelation and high-band energy.
    z = y * np.hanning(WINDOW)
    spec = abs(np.fft.rfft(z, 2048))**2
    freqs = np.fft.rfftfreq(2048, 1/22050)
    bands = np.arange(250, 3750, 125)
    bank = np.exp(-.5*((freqs[:,None]-bands[None,:])/145.)**2)
    feat = np.log10(spec @ bank + 1e-8)
    feat -= feat.mean(axis=1, keepdims=True)
    acf = np.fft.irfft(spec, 2048)[:,:180]
    voiced = acf[:,45:170].max(axis=1) / np.maximum(acf[:,0],1e-8)
    return len(x)/22050., feat, rms, voiced


@lru_cache(maxsize=1)
def _reference():
    import numpy as np
    with TemporaryDirectory(prefix='nerva-voice-ref-') as temp:
        folder = Path(temp)
        def get(pair):
            i,kana = pair
            _, f, rms, voiced = _frames(_say(folder, kana, 165, str(i)))
            accept = (rms > rms.max()*.45) & (voiced > .30)
            if not accept.any():
                raise ValueError('voice calibration has no vowel')
            return np.median(f[accept], axis=0)
        with ThreadPoolExecutor(max_workers=5) as workers:
            return np.stack(list(workers.map(get, enumerate('あいうえお'))))


def analyze(path):
    import numpy as np
    refs = _reference()
    duration, feat, rms, voiced = _frames(path)
    distance = ((feat[:, None, :]-refs[None, :, :])**2).mean(axis=2)
    rel = distance - distance.min(axis=1, keepdims=True)
    likelihood = np.exp(-rel/.075)
    likelihood /= likelihood.sum(axis=1, keepdims=True)
    floor = max(.003, float(np.quantile(rms,.9))*.09)
    level = np.clip((rms-floor) / max(floor*3,.009),0,1)
    periodic = np.clip((voiced-.17)/.24,0,1)
    weight = likelihood * (level * periodic * .86)[:,None]
    # Blend neighbouring snapshots, not closed gaps. Silence stays neutral.
    for ch in range(5):
        smoothed = np.convolve(np.pad(weight[:, ch],(2,2)), [.10,.23,.34,.23,.10],mode='valid')
        weight[:, ch] = np.where(level>0,smoothed,0)
    return {'duration':duration,'hop':HOP/22050.,'weights':weight.round(3).tolist()}


def prepare(folder, packets):
    lines = [f['statement'] for packet in packets for f in json.loads(packet['canonical_facts'])]
    line = '\n'.join(lines)
    # say supports embedded engine directives; speak only plain text. Keep
    # the original canonical facts available even when voice is unavailable.
    if not line.strip() or len(line)>MAX_CHARS or '[[' in line or re.search(r'[\x00-\x08\x0b-\x1f\x7f]', line):
        return {'state':'text_only'}
    name = 'speech-' + packets[0]['id']
    try:
        wav = _say(folder,line,RATE.get(packets[0]['tone'],170),name)
        track = analyze(wav)
        return dict(track,state='ready',file=wav.name, text_sha256=hashlib.sha256(line.encode()).hexdigest())
    except (OSError, ValueError, ImportError, wave.Error, subprocess.SubprocessError) as exc:
        return {'state':'unavailable','error':type(exc).__name__}
