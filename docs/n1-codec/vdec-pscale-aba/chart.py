"""Write the two report figures from summary.json with no third-party dependencies."""
import json
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
data = json.loads((ROOT / "summary.json").read_text())
white, sub, base, trial, budget = "#f1f5f9", "#b8c9da", "#9cb7e9", "#51e1be", "#ffcd7a"


def draw(zh):
    def label(cn, en):
        return cn if zh else en

    title = label("N1 实测   /   文字保真度与交替编码", "N1   /   Luma fidelity and alternating inputs")
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 584" width="1120" height="584">',
           f'<title>{escape(title)}</title>', '<rect width="1120" height="584" rx="20" fill="#0c1728"/>',
           '<g font-family="Arial, Microsoft YaHei, Noto Sans CJK SC, sans-serif">']

    def text(x, y, s, size=19, color=white, weight=400):
        svg.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
                   f'font-weight="{weight}">{escape(s)}</text>')

    def box(x, y, w, h, color, r=5):
        svg.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="{r}" fill="{color}"/>')

    text(38, 52, title, 30, white, 700)
    text(38, 88, label("1080p 合成图    /    软硬交替，关闭 CPU 亮度校正",
                       "Synthetic 1080p    /    Alternating VDEC and CPU, correction off"), 19, sub)
    for i, c in enumerate((base, trial)):
        x = 785 + i*158
        box(x, 39, 18, 18, c)
        text(x+28, 56, label("模式 ", "Mode ") + str(3*i), 20, c, 700)
    for col in range(2):
        x = 32+col*540
        box(x, 118, 516, 392, "#14253b", 13)
        heading = (label("解码亮度 PSNR    /    dB ↑", "Decoded Y PSNR    /    dB ↑"),
                   label("H.264 编码均值    /    ms ↓", "Mean encode time    /    ms ↓"))[col]
        text(x+24, 161, heading, 23, white, 700)
        for i, scene in enumerate(("desktop", "scene-q55")):
            y = 207+146*i
            text(x+24, y, (label("桌面细字", "Desktop"), label("密集纹理", "Dense texture"))[i], 19, sub)
            for j, c in enumerate((base, trial)):
                if col:
                    key = scene+"/VC/"+("1" if j else "pooled")
                    v = data["encodes"][key]["mean_ms"]
                else:
                    v = data["quality"][scene+"/"+str(j)]["v_ref"]["psnr"]
                width = 396*v/(30 if col else 42)
                ty = y+18+37*j
                box(x+24, ty, width, 23, c)
                label_x = x+36+width
                if col:
                    label_x = max(label_x, x+36+396*(1000/60)/30)
                text(round(label_x, 2), ty+19, f"{v:.2f}", 19, c, 700)
        if col:
            pos = x+24+396*(1000/60)/30
            svg.append(f'<path d="M{pos} 202 V445" stroke="{budget}" stroke-width="2" stroke-dasharray="5 5"/>')
            text(x+24, 483, label("虚线为 60 fps 的单帧预算 16.67 ms", "Dashed line = 16.67 ms per frame at 60 fps"), 18, budget)
        else:
            text(x+24, 483, label("与 JPEG 压缩前原图比较", "Reference = original before JPEG compression"), 18, sub)
    text(38, 555, label("0 → 3 → 0     每场景合并两次基线 192 帧，对比模式 3 的 96 帧。编码计时只含 P 帧。",
                         "0 → 3 → 0     Per scene, 192 pooled baseline vs 96 mode 3 P frames. Encode timing only."), 18, sub)
    svg.append("</g></svg>")
    name = "comparison.zh-CN.svg" if zh else "comparison.svg"
    (ROOT / name).write_bytes(("\n".join(svg)+"\n").encode())


if __name__ == "__main__":
    draw(True)
    draw(False)
