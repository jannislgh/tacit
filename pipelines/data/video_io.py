import av
import numpy as np


def read_video_rgb(filename):
    """Liest ein Video als uint8-Array (T, H, W, 3) in RGB.

    Ersatz fuer torchvision.io.read_video, das in neueren torchvision-Versionen entfernt wurde.
    """
    with av.open(filename) as container:
        frames = [frame.to_ndarray(format="rgb24") for frame in container.decode(video=0)]
    if not frames:
        return np.zeros((0, 0, 0, 3), dtype=np.uint8)
    return np.stack(frames)
