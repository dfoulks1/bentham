import math


def generate_bentham_panopticon(
    filename="bentham-panopticon.svg",
    size=240,
    stroke_width=2.8,
    stroke_color="currentColor",
    num_cells=12
):
    cx, cy = size / 2, size / 2
    outer_r = 98
    inner_r = 84

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
        f'width="{size}" height="{size}" fill="none" '
        f'stroke="{stroke_color}" stroke-width="{stroke_width}" '
        f'stroke-linecap="round" stroke-linejoin="round">',
        # Outer and inner Panopticon rotunda rings
        f'  <circle cx="{cx}" cy="{cy}" r="{outer_r}" />',
        f'  <circle cx="{cx}" cy="{cy}" r="{inner_r}" />',
    ]

    # Radial cell partition walls around the perimeter ring
    for i in range(num_cells):
        angle = (2 * math.pi / num_cells) * i
        x1 = cx + inner_r * math.cos(angle)
        y1 = cy + inner_r * math.sin(angle)
        x2 = cx + outer_r * math.cos(angle)
        y2 = cy + outer_r * math.sin(angle)
        svg.append(f'  <line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" />')

    # Clip path so the portrait tucks cleanly inside the inner rotunda wall
    svg.extend([
        "  <defs>",
        f'    <clipPath id="rotunda-clip"><circle cx="{cx}" cy="{cy}" r="{inner_r - 1}" /></clipPath>',
        "  </defs>",
        '  <g clip-path="url(#rotunda-clip)">',
    ])

    bust_paths = [
        # Hat crown & wide Quaker brim
        "M 96 76 C 98 54, 134 52, 144 72",
        "M 66 88 C 63 74, 90 70, 122 72 C 152 74, 178 78, 174 90 C 171 99, 156 98, 144 94",
        "M 66 88 C 68 99, 82 102, 92 100",
        # Hair
        "M 88 94 C 80 110, 78 128, 82 142",
        "M 95 98 C 90 114, 88 130, 92 144",
        "M 148 92 C 156 108, 158 126, 152 140",
        "M 142 96 C 148 112, 148 128, 142 140",
        # Jawline & chin
        "M 94 98 C 92 124, 102 142, 120 144 C 134 145, 144 130, 144 110",
        # Spectacles
        "M 104 108 A 6.5 6.5 0 1 0 104 107.9 Z",
        "M 125 108 A 6.5 6.5 0 1 0 125 107.9 Z",
        "M 110.5 107 Q 114.5 104.5 118.5 107",
        "M 131.5 107 L 144 104.5",
        # Nose & mouth
        "M 114.5 108 L 112 120 Q 115 123 118.5 120",
        "M 109 129 Q 116 131 123 129",
        "M 113 135 Q 117 136 120 135",
        # Cravat & coat shoulders (clipped cleanly by the inner ring)
        "M 100 143 L 110 155 L 120 146 L 130 155 L 138 142",
        "M 112 155 L 108 186",
        "M 126 155 L 130 186",
        "M 119 153 L 119 184",
        "M 92 145 L 86 164 L 96 170 L 92 194",
        "M 144 143 L 150 162 L 140 168 L 144 194",
        "M 88 154 C 66 162, 54 176, 48 196",
        "M 150 152 C 172 160, 184 174, 190 196",
    ]

    for d in bust_paths:
        svg.append(f'    <path d="{d}" />')

    svg.extend([
        "  </g>",
        "</svg>"
    ])

    with open(filename, "w", encoding="utf-8") as f:
        f.write("\n".join(svg))
    print(f"Wrote {filename}")


if __name__ == "__main__":
    generate_bentham_panopticon()
