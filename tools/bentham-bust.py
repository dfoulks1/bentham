def generate_bentham_bust(
    filename="bentham-bust.svg",
    size=240,
    stroke_width=3.0,
    stroke_color="currentColor"
):
    paths = [
        # Hat crown
        "M 86 68 C 88 38, 134 36, 146 62",
        # Wide Quaker hat brim
        "M 46 84 C 42 66, 78 60, 118 62 C 156 64, 190 70, 186 86 C 182 98, 162 96, 148 92",
        "M 46 84 C 48 98, 66 102, 78 100",
        # Hair (left & right shoulder-length waves)
        "M 76 92 C 66 112, 62 134, 68 150",
        "M 84 96 C 78 116, 76 136, 80 152",
        "M 152 88 C 162 108, 166 130, 158 148",
        "M 144 92 C 152 112, 154 132, 146 148",
        # Jawline & chin
        "M 84 96 C 82 128, 94 152, 116 154 C 134 155, 146 136, 146 112",
        # Spectacles (two round frames + bridge + temple arm)
        "M 96 108 A 8 8 0 1 0 96 107.9 Z",
        "M 122 108 A 8 8 0 1 0 122 107.9 Z",
        "M 104 107 Q 109 104 114 107",
        "M 130 107 L 146 104",
        # Nose & mouth
        "M 109 108 L 106 124 Q 110 127 114 124",
        "M 103 135 Q 112 137 120 135",
        "M 108 142 Q 113 143 117 142",
        # Cravat / collar folds
        "M 92 152 L 104 166 L 116 156 L 128 166 L 138 150",
        "M 106 166 L 102 192",
        "M 122 166 L 126 192",
        "M 114 164 L 114 188",
        # Coat lapels & shoulders
        "M 82 154 L 74 176 L 86 184 L 82 204",
        "M 146 152 L 154 174 L 142 182 L 146 204",
        "M 76 164 C 52 172, 38 186, 34 204",
        "M 152 162 C 176 170, 192 184, 198 204",
    ]

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
        f'width="{size}" height="{size}" fill="none" '
        f'stroke="{stroke_color}" stroke-width="{stroke_width}" '
        f'stroke-linecap="round" stroke-linejoin="round">'
    ]
    for d in paths:
        svg.append(f'  <path d="{d}" />')
    svg.append("</svg>")

    with open(filename, "w", encoding="utf-8") as f:
        f.write("\n".join(svg))
    print(f"Wrote {filename}")


if __name__ == "__main__":
    generate_bentham_bust()
