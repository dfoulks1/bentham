def generate_bentham_seated(
    filename="bentham-seated.svg",
    size=240,
    stroke_width=2.8,
    stroke_color="currentColor"
):
    paths = [
        # Hat crown & wide brim
        "M 102 42 C 103 26, 128 25, 134 40",
        "M 82 50 C 80 40, 100 38, 120 39 C 140 40, 156 44, 154 52 C 151 58, 140 56, 134 54",
        "M 82 50 C 84 57, 94 58, 100 57",
        # Head, hair & minimal features
        "M 98 54 C 92 66, 90 78, 94 86",
        "M 136 52 C 142 64, 144 76, 140 84",
        "M 102 56 C 101 74, 108 86, 120 86 C 130 86, 136 76, 136 62",
        "M 118 62 L 116 71 L 120 72",
        "M 114 77 Q 119 78 123 77",
        # Coat & torso
        "M 96 86 C 82 94, 78 112, 82 142 L 106 146",
        "M 136 84 C 148 92, 154 108, 152 132",
        "M 106 86 L 116 106 L 128 86",
        "M 116 106 L 116 138",
        # Arms & hands resting on knees
        "M 84 100 C 80 116, 86 128, 104 134",
        "M 104 134 C 110 132, 116 135, 114 140 C 109 142, 103 140, 104 134 Z",
        "M 148 98 C 154 114, 152 126, 142 132",
        "M 142 132 C 148 131, 154 134, 151 139 C 146 141, 141 138, 142 132 Z",
        # Walking stick ("Dapple")
        "M 112 124 C 112 117, 122 117, 122 124",
        "M 120 123 L 146 206",
        # Breeches, stockings & buckled shoes
        "M 102 144 L 128 144 C 136 144, 140 150, 138 164 L 124 164 L 124 148",
        "M 138 142 L 154 142 C 162 142, 166 148, 164 162 L 150 162",
        "M 126 164 L 128 194",
        "M 136 164 L 136 194",
        "M 126 194 L 144 202 L 142 208 L 122 204 Z",
        "M 152 162 L 154 190",
        "M 162 162 L 162 190",
        "M 152 190 L 170 198 L 168 204 L 148 200 Z",
        # Chair frame
        "M 66 106 C 72 108, 78 108, 82 108",
        "M 66 106 L 74 160 L 124 160",
        "M 76 160 L 72 206",
        "M 86 160 L 84 198",
        "M 116 160 L 116 198",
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
    generate_bentham_seated()
