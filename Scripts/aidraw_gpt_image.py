"""Venus AIDraw / GPT-Image 2.5 Sunburst client.

Docs (read via iWiki MCP):
  https://iwiki.woa.com/p/4008213661  AIDraw 生图/生视频 接口文档
  https://iwiki.woa.com/p/4014962924  【GPT Image 1/2/2.5/2.6】接口文档
  https://iwiki.woa.com/p/4007840616  生图/生视频 - 外部闭源模型 API 文档

Auth: set VENUS_TOKEN to the proxy token generated at
  https://venus.woa.com/#/openapi/accountManage/personalAccount
(choose a 正式应用组 with external-model permission; see p/4009051062)

Usage:
  python aidraw_gpt_image.py --prompt "A red fox in autumn forest" --output fox.png
  python aidraw_gpt_image.py --prompt "把右上角框内改成蓝色" --image ref.png --output edited.png
  python aidraw_gpt_image.py --prompt "..." --image https://xxx/a.png --image b.jpg
"""

import argparse
import base64
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.request

ENDPOINTS = {
    "domestic": "http://v2.open.venus.oa.com/llmproxy",
    "sg": "https://sg-v2.open.venus.woa.com/chatproxy",
    "public": "https://tokenmarket.3g.qq.com/llmproxy",
}
DEFAULT_MODEL = "gpt-image-2.5-sunburst"


def to_image_url(value: str) -> dict:
    """Accept an https URL or a local file (converted to a data URL)."""
    if value.startswith("https://"):
        return {"image_url": value}
    if not os.path.isfile(value):
        raise SystemExit("image not found: " + value)
    mime = mimetypes.guess_type(value)[0] or "image/png"
    with open(value, "rb") as f:
        raw = f.read()
    if len(raw) > 20 * 1024 * 1024:
        raise SystemExit("single image exceeds 20 MiB: " + value)
    return {"image_url": "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode())}


def post(base: str, path: str, payload: dict, token: str) -> dict:
    req = urllib.request.Request(
        base + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": "Bearer " + token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise SystemExit("HTTP %s: %s" % (e.code, body[:2000]))


def save(result: dict, output: str) -> None:
    data = result.get("data") or []
    if not data:
        raise SystemExit("no image in response: " + json.dumps(result, ensure_ascii=False)[:2000])
    item = data[0]
    if item.get("b64_json"):
        raw = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=120) as r:
            raw = r.read()
    else:
        raise SystemExit("unexpected response item: " + json.dumps(item, ensure_ascii=False)[:1000])
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    with open(output, "wb") as f:
        f.write(raw)
    print("saved", output, len(raw), "bytes")


def main() -> None:
    p = argparse.ArgumentParser(description="Venus AIDraw GPT-Image 2.5 Sunburst")
    p.add_argument("--prompt", required=True, help="text instruction")
    p.add_argument("--image", action="append", default=[],
                   help="https URL or local file; repeatable, 1~16 images")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--size", default="1024x1024")
    p.add_argument("--quality", default="medium", choices=["low", "medium", "high"])
    p.add_argument("--output", default="generated_image.png")
    p.add_argument("--env", default="domestic", choices=list(ENDPOINTS))
    p.add_argument("--base-url", default=None, help="override endpoint base")
    p.add_argument("--stream", action="store_true", help="SSE stream (not decoded by this script)")
    args = p.parse_args()

    token = os.environ.get("VENUS_TOKEN")
    if not token:
        raise SystemExit("set VENUS_TOKEN first (Venus 代理 token)")

    base = args.base_url or ENDPOINTS[args.env]
    if args.image:
        if len(args.image) > 16:
            raise SystemExit("/images/edits supports at most 16 images")
        payload = {
            "model": args.model,
            "prompt": args.prompt,
            "images": [to_image_url(v) for v in args.image],
            "size": args.size,
            "quality": args.quality,
            "stream": args.stream,
        }
        path = "/images/edits"
    else:
        payload = {
            "model": args.model,
            "prompt": args.prompt,
            "size": args.size,
            "quality": args.quality,
            "n": 1,
            "stream": args.stream,
        }
        path = "/images/generations"

    result = post(base, path, payload, token)
    save(result, args.output)


if __name__ == "__main__":
    main()
