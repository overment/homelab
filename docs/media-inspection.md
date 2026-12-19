# Inspect a clip without uploading it

From the snapshot root on Apple Silicon macOS, build just the tools. Nix with flakes enabled may download dependencies. Nothing here changes a profile or starts a worker.

```sh
media=$(nix build --no-link --print-out-paths --no-update-lock-file 'path:.#media-tools')
frames=$(nix build --no-link --print-out-paths --no-update-lock-file 'path:.#video-frames')
```

## Make two slides and find the change

Continue in the same shell after both builds succeed. The rest works offline. Use a private `TMPDIR` outside the snapshot. Stop if any command fails.

```sh
umask 077
work=$(mktemp -d "${TMPDIR:?}/media.XXXXXXXX")
"$media/bin/ffmpeg" -nostdin -v error -f lavfi \
  -i "color=red:s=320x180:r=4:d=2,drawbox=color=blue:t=fill:enable='gte(t,1)'" \
  -c:v ffv1 "$work/slides.mkv"
"$media/bin/ffprobe" -v error -show_entries stream=codec_name,width,height:format=duration \
  -of json "$work/slides.mkv"
"$frames/bin/video-frames" --out "$work/stills" "$work/slides.mkv"
cat "$work/stills/manifest.json"
```

Look for two seconds of video and two PNGs. `frame-01.png` should be red at `sourceUs: 0`; `frame-02.png` should be blue at `sourceUs: 1000000` (`frameMs: 1000`). The manifest identifies the source and stills by SHA-256. Open the stills locally and compare with playback. Delete the temporary directory when done.

For your own material use an approved, unchanged local MOV, MP4, Matroska or WebM, at most 1 GiB and one hour. Audio is optional. Give `--out` a **new** directory. Keep both images and metadata private. The sampler checks four times per second, skips black and similar images and saves up to 12 distinct stills. Times refer to the displayed frames, not necessarily the start of an event. Short changes can be missed; an all-black clip can have no stills.

## What the other binaries do

[media-tools](../tools/media-tools/default.nix) pairs headless FFmpeg and FFprobe with yt-dlp, Deno and the EJS scripts in yt-dlp's Python environment. You don't need a URL, browser profile or account for this walkthrough. Even metadata requests for remote videos can contact a site. Don't pass cookies or enable remote components. Only use sources you have permission to access.

To [test the pairing](../tools/tests/media-tools.nix), including local captions and the Deno runtime, and repeat the [sampler tests](../tools/video-frames/test_video_frames.py):

```sh
nix build --no-link --no-update-lock-file 'path:.#checks.aarch64-darwin.media-tools' 'path:.#checks.aarch64-darwin.video-frames'
```
