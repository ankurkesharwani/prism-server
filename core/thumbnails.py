"""Video thumbnails: small JPEG frames grabbed with ffmpeg (optional) and cached on disk.

Thumbnails are made lazily, the first time the web page or a player asks for
one, and stored as "<video id>_<file size>.jpg" in a folder next to the
database. Including the size means a changed file gets a fresh thumbnail.
"""

import os
import subprocess
import threading


class Thumbnailer:
    def __init__(self, cache_dir, ffmpeg_path):
        self.cache_dir = cache_dir
        self.ffmpeg_path = ffmpeg_path
        self.ffmpeg_slots = threading.Semaphore(2)   # at most 2 ffmpeg processes at a time
        self.failed = set()  # (video id, size) we couldn't make a thumbnail for; don't retry
        os.makedirs(cache_dir, exist_ok=True)

    def forget(self, video_id):
        """Delete the cached thumbnails of a video (used when it's deleted)."""
        prefix = f"{video_id}_"
        for file_name in os.listdir(self.cache_dir):
            if file_name.startswith(prefix) and file_name.endswith(".jpg"):
                try:
                    os.remove(os.path.join(self.cache_dir, file_name))
                except OSError:
                    pass

    @staticmethod
    def _video_filter(video):
        """The ffmpeg -vf filter chain for a video.

        3D videos contain two pictures (one per eye) side by side or top/bottom,
        and VR videos are very distorted at the edges. Cropping to one eye and
        the centre gives a thumbnail that looks like a normal picture.
        """
        tags = {name for name, _ in video["tags"]}
        filters = []
        if "3d-sbs" in tags:
            filters.append("crop=iw/2:ih:0:0")      # left eye only
        elif "3d-tb" in tags:
            filters.append("crop=iw:ih/2:0:0")      # top eye only
        if tags & {"vr180", "vr360", "fisheye"}:
            filters.append("crop=iw/2:ih/2")        # centre of the view, less distortion
        filters.append("scale=320:-2")              # 320 px wide, height to match (even number)
        return ",".join(filters)

    def get(self, video, full_path):
        """Path of the thumbnail JPEG for a video (making it if needed), or None."""
        thumbnail_path = os.path.join(self.cache_dir, f"{video['id']}_{video['size']}.jpg")
        if os.path.exists(thumbnail_path):
            return thumbnail_path
        cache_key = (video["id"], video["size"])
        if cache_key in self.failed:
            return None

        video_filter = self._video_filter(video)
        # Write to a temporary name and rename when done, so a half-written file is never served.
        temp_path = f"{thumbnail_path}.{threading.get_ident()}.tmp.jpg"
        with self.ffmpeg_slots:
            if os.path.exists(thumbnail_path):  # another request made it while we waited
                return thumbnail_path
            for seek_seconds in ("30", "3", "0"):  # short clips: fall back to an earlier frame
                command = [self.ffmpeg_path, "-nostdin", "-loglevel", "error", "-y",
                           "-ss", seek_seconds, "-i", full_path,
                           "-frames:v", "1", "-vf", video_filter, "-q:v", "5", temp_path]
                try:
                    subprocess.run(command, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                    os.replace(temp_path, thumbnail_path)
                    return thumbnail_path
            try:
                os.remove(temp_path)
            except OSError:
                pass
        self.failed.add(cache_key)
        return None
