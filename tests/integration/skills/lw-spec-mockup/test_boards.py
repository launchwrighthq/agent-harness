"""The lw-spec-mockup library draws the worked board and resolves the token files."""

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from agent_harness.spec.board import page_source

PACKAGE = Path(__file__).resolve().parents[4]
SKILL = PACKAGE / "skills" / "lw-spec-mockup"


def python(code: str, skill: Path = SKILL) -> subprocess.CompletedProcess[str]:
    prelude = (
        f"import sys; sys.path.insert(0, {json.dumps(str(skill))}); "
        "from boards import Board, node_module, tokens; "
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", prelude + code],
        capture_output=True,
        text=True,
        check=False,
    )


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
    )


ROLES = (
    '{"surface": "#ffffff", "ink": "#111111", "muted": "#666666", "line": "#dddddd", '
    '"accent": "#2563eb", "on-accent": "#fefefe", "control": "#f4f4f5", '
    '"scrim": "rgba(0,0,0,0.5)", "danger": "#dc2626", "success": "#16a34a"}'
)


def test_draws_the_worked_board_as_svg_with_the_token_colours_and_the_legend(
    tmp_path: Path,
) -> None:
    subprocess.run(
        [sys.executable, "-B", str(SKILL / "example.py"), str(tmp_path)],
        capture_output=True,
        check=True,
    )

    svg = (tmp_path / "desktop-empty.svg").read_text(encoding="utf-8")

    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert ">Settings: the empty state</text>" in svg
    assert 'fill="#f4f4f5"' in svg
    assert ">The page title  (R1)</text>" in svg


def test_refuses_a_token_that_the_token_file_does_not_hold(tmp_path: Path) -> None:
    css = tmp_path / "tokens.css"
    css.write_text(":root { --bg: #fff; }\n", encoding="utf-8")

    done = python(f'tokens({json.dumps(str(css))})["ink"]')

    assert done.returncode == 1
    assert "KeyError: 'no token --ink'" in done.stderr


def test_resolves_a_token_that_points_at_another_one(tmp_path: Path) -> None:
    css = tmp_path / "tokens.css"
    css.write_text(
        ":root { --blue: #2563eb; --accent: var(--blue); }\n.dark { --blue: #60a5fa; }\n",
        encoding="utf-8",
    )
    f = json.dumps(str(css))

    done = python(f'print(tokens({f})["accent"], tokens({f}, "dark")["accent"])')

    assert done.stdout.strip() == "#2563eb #60a5fa"


def test_finds_node_modules_in_the_main_checkout_from_a_worktree(tmp_path: Path) -> None:
    main = tmp_path / "main"
    skill = main / ".claude" / "skills" / "lw-spec-mockup"
    skill.mkdir(parents=True)
    git(tmp_path, "init", "--quiet", str(main))
    (skill / "boards.py").write_bytes((SKILL / "boards.py").read_bytes())
    git(main, "add", ".")
    git(main, "commit", "--quiet", "-m", "skill")
    (main / "node_modules" / "icons").mkdir(parents=True)
    tree = main / ".claude" / "worktrees" / "w"
    git(main, "worktree", "add", "--quiet", "--detach", str(tree), "HEAD")

    done = python(
        'print(node_module("icons"))', skill=tree / ".claude" / "skills" / "lw-spec-mockup"
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == str((main / "node_modules" / "icons").resolve())


def test_fills_with_a_gradient_and_clips_to_a_public_region() -> None:
    done = python(
        "b = Board(100, 100); g = b.gradient([(0, '#000'), (1, '#fff', 0)], x2=0, y2=1); "
        "b.clip(0, 0, 50, 50, r=8); b.rect(0, 0, 100, 100, g); b.clip_end(); print(b.svg())"
    )

    svg = done.stdout
    assert done.returncode == 0, done.stderr
    assert '<linearGradient id="grad1" x1="0" y1="0" x2="0" y2="1">' in svg
    assert '<stop offset="1" stop-color="#fff" stop-opacity="0"/>' in svg
    assert (
        '<g clip-path="url(#clip2)"><rect x="0.0" y="0.0" width="100.0" height="100.0" rx="0" '
        'fill="url(#grad1)"/></g>'
    ) in svg


def test_starts_a_gradient_at_another_corner_under_an_id_of_its_own() -> None:
    done = python(
        "b = Board(10, 10); s = [(0, '#000'), (1, '#fff')]; "
        "print(b.gradient(s), b.gradient(s, x1=1, y1=1, x2=0, y2=0), "
        "b.gradient(s, radial=True, x1=1, y1=1)); print(b.svg())"
    )

    assert done.returncode == 0, done.stderr
    ids, svg = done.stdout.split("\n", 1)
    assert ids == "url(#grad1) url(#grad2) url(#grad3)"
    assert '<linearGradient id="grad1" x1="0" y1="0" x2="1" y2="0">' in svg
    assert '<linearGradient id="grad2" x1="1" y1="1" x2="0" y2="0">' in svg
    assert '<radialGradient id="grad3"><stop' in svg


def test_draws_the_base_pieces_from_the_role_tokens() -> None:
    done = python(
        f"t = {ROLES}; b = Board(400, 400); b.scrim(0, 0, 400, 400, t); "
        "b.button(10, 10, 120, 'Save', t); b.toggle(10, 70, True, t); "
        "b.field(10, 110, 200, t, placeholder='Name'); b.spinner(300, 300, 12, t); "
        "b.toast(200, 350, 'Saved', t, tone='success'); "
        "y = b.dialog(40, 150, 320, t, 'Delete the order?', 'It cannot come back.', "
        "('Cancel', 'Delete')); print(round(y)); print(b.svg())"
    )

    assert done.returncode == 0, done.stderr
    bottom, svg = done.stdout.split("\n", 1)
    assert int(bottom) > 150
    assert 'fill="rgba(0,0,0,0.5)"' in svg
    assert 'rx="22.0" fill="#2563eb"' in svg
    assert ">Save</text>" in svg
    assert ">Name</text>" in svg
    assert ">Delete the order?</text>" in svg
    assert 'fill="#16a34a"' in svg


def test_maps_a_role_to_the_token_name_of_the_project() -> None:
    done = python(
        "b = Board(10, 10, roles={'accent': 'brand'}); "
        "b.button(0, 0, 80, 'Go', {'brand': '#ff0000', 'on-accent': '#fff'}); print(b.svg())"
    )

    assert done.returncode == 0, done.stderr
    assert 'fill="#ff0000"' in done.stdout


def test_draws_a_console_page_in_a_phone_browser() -> None:
    done = python(
        "b = Board(500, 900); "
        "f = b.console_phone(0, 0, '#ffffff', '#111111', '#f4f4f5', 'Orders', url='admin.test'); "
        "print(f.top); print(b.svg())"
    )

    top, svg = done.stdout.split("\n", 1)
    assert done.returncode == 0, done.stderr
    assert float(top) == 54 + 40 + 48
    assert ">admin.test</text>" in svg
    assert ">Orders</text>" in svg


def test_draws_icons_from_a_folder_of_svg_files_and_from_a_json_of_paths(tmp_path: Path) -> None:
    (tmp_path / "svg").mkdir()
    (tmp_path / "svg" / "star.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -960 960 960">'
        '<path d="M1 1h2"/></svg>',
        encoding="utf-8",
    )
    (tmp_path / "icons.json").write_text(
        json.dumps({"dot": {"d": "M2 2h4", "viewBox": "0 0 16 16"}}), encoding="utf-8"
    )
    folder, table = json.dumps(str(tmp_path / "svg")), json.dumps(str(tmp_path / "icons.json"))

    done = python(
        f"a = Board(50, 50, icons={folder}); a.icon('star', 0, 0, 24, '#123456'); "
        f"b = Board(50, 50, icons={table}); b.icon('dot', 0, 0, 24, '#123456'); "
        "print(a.svg()); print(b.svg())"
    )

    assert done.returncode == 0, done.stderr
    assert 'viewBox="0 -960 960 960" fill="currentColor"' in done.stdout
    assert '<path d="M1 1h2"/>' in done.stdout
    assert 'viewBox="0 0 16 16" fill="currentColor"' in done.stdout
    assert '<path d="M2 2h4"/>' in done.stdout


def test_draws_a_row_of_tabs_with_one_active_and_an_underlined_link() -> None:
    done = python(
        f"t = {ROLES}; b = Board(400, 100); "
        "y = b.tabbar(0, 10, 400, ['Orders', 'Refunds'], 'Refunds', t); "
        "b.link(20, 80, 'Open the order', t); print(y); print(b.svg())"
    )

    assert done.returncode == 0, done.stderr
    bottom, svg = done.stdout.split("\n", 1)
    assert float(bottom) == 10 + 44
    assert 'fill="#666666" font-weight="400" text-anchor="start">Orders</text>' in svg
    assert 'fill="#111111" font-weight="600" text-anchor="start">Refunds</text>' in svg
    assert svg.count('height="2.0" rx="1" fill="#2563eb"') == 1
    assert (
        'fill="#2563eb" font-weight="400" text-anchor="start" text-decoration="underline">'
        "Open the order</text>"
    ) in svg


def test_refuses_an_active_tab_that_the_row_does_not_hold() -> None:
    done = python(f"t = {ROLES}; Board(400, 100).tabbar(0, 0, 400, ['Orders'], 'Refunds', t)")

    assert done.returncode == 1
    assert "tabbar: the active tab 'Refunds' is not one of ['Orders']" in done.stderr


def test_refuses_tabs_that_are_wider_than_the_row() -> None:
    done = python(
        f"t = {ROLES}; Board(400, 100).tabbar(0, 0, 60, ['Orders', 'Refunds'], 'Orders', t)"
    )

    assert done.returncode == 1
    assert "tabbar: the tabs need" in done.stderr
    assert "and the row has 60" in done.stderr


def test_embeds_a_font_file_as_a_font_face_in_the_format_of_its_suffix(tmp_path: Path) -> None:
    (tmp_path / "brand.ttf").write_bytes(b"font")
    (tmp_path / "brand.woff2").write_bytes(b"font")
    ttf, woff2 = json.dumps(str(tmp_path / "brand.ttf")), json.dumps(str(tmp_path / "brand.woff2"))

    done = python(
        f"b = Board(10, 10); print(b.embed_font('Brand', {ttf}, '400')); "
        f"b.embed_font('Brand', {woff2}); print(b.svg())"
    )

    assert done.returncode == 0, done.stderr
    family, svg = done.stdout.split("\n", 1)
    assert family == "'Brand'"
    assert (
        "<style>@font-face{font-family:'Brand';font-weight:400;"
        "src:url(data:font/ttf;base64,Zm9udA==) format('truetype')}</style>"
    ) in svg
    assert "src:url(data:font/woff2;base64,Zm9udA==) format('woff2')" in svg


def test_refuses_a_font_file_of_another_suffix(tmp_path: Path) -> None:
    (tmp_path / "brand.eot").write_bytes(b"font")

    done = python(f"Board(10, 10).embed_font('Brand', {json.dumps(str(tmp_path / 'brand.eot'))})")

    assert done.returncode == 1
    assert "brand.eot: embed_font reads woff2, woff, ttf, otf only" in done.stderr


SETS_CSS = (
    ":root { --ink: #111111; --bg: #ffffff; }\n"
    ".dark { --ink: #fafafa; }\n"
    ".contrast { --ink: #000000; }\n"
)


def test_reads_a_named_token_set_on_top_of_the_light_values(tmp_path: Path) -> None:
    css = tmp_path / "tokens.css"
    css.write_text(SETS_CSS, encoding="utf-8")
    f = json.dumps(str(css))

    done = python(
        f"t = tokens({f}, 'contrast', sets={{'contrast': ('.contrast',)}}); "
        f"print(t['ink'], t['bg'], tokens({f})['ink'], tokens({f}, 'dark')['ink'])"
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "#000000 #ffffff #111111 #fafafa"


def test_refuses_a_token_set_that_no_argument_names(tmp_path: Path) -> None:
    css = tmp_path / "tokens.css"
    css.write_text(SETS_CSS, encoding="utf-8")

    done = python(f"tokens({json.dumps(str(css))}, 'contrast')")

    assert done.returncode == 1
    assert "ValueError: unknown token set 'contrast': light, dark" in done.stderr


def project(tmp_path: Path, config: str) -> Path:
    """A project with the library installed and `config` as its harness config. Gives the
    skill folder."""
    skill = tmp_path / ".claude" / "skills" / "lw-spec-mockup"
    skill.mkdir(parents=True)
    (skill / "boards.py").write_bytes((SKILL / "boards.py").read_bytes())
    (tmp_path / ".agents").mkdir()
    (tmp_path / ".agents" / "harness.toml").write_text(config, encoding="utf-8")
    return skill


def test_imports_a_project_module_from_the_folder_of_the_config_key(tmp_path: Path) -> None:
    skill = project(tmp_path, '[specs]\nmockupLibrary = "docs/specs/boardlib"\n')
    library = tmp_path / "docs" / "specs" / "boardlib"
    library.mkdir(parents=True)
    (library / "console_pieces.py").write_text("LABEL = 'Orders'\n", encoding="utf-8")

    done = python("import console_pieces; print(console_pieces.LABEL); print(sys.path[-1])", skill)

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["Orders", str(library.resolve())]


def test_keeps_the_shipped_library_ahead_of_a_project_module_of_the_same_name(
    tmp_path: Path,
) -> None:
    skill = project(tmp_path, '[specs]\nmockupLibrary = "boardlib"\n')
    (tmp_path / "boardlib").mkdir()
    (tmp_path / "boardlib" / "boards.py").write_text("Board = None\n", encoding="utf-8")

    done = python("import importlib, boards; print(importlib.reload(boards).__file__)", skill)

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == str(skill / "boards.py")


def test_adds_no_folder_when_the_config_names_no_library(tmp_path: Path) -> None:
    skill = project(tmp_path, '[specs]\nout = "dist"\n')

    done = python("import boards; print(boards.library_dir())", skill)

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "None"


def test_refuses_a_library_path_that_leaves_the_repository(tmp_path: Path) -> None:
    skill = project(tmp_path, '[specs]\nmockupLibrary = "../boardlib"\n')

    done = python("pass", skill)

    assert done.returncode == 1
    assert (
        "ValueError: specs.mockupLibrary must be a folder path relative to the repository root, "
        "with no `..` part, got '../boardlib'."
    ) in done.stderr


def test_refuses_a_library_path_that_is_no_folder(tmp_path: Path) -> None:
    skill = project(tmp_path, '[specs]\nmockupLibrary = "docs/boardlib"\n')

    done = python("pass", skill)

    assert done.returncode == 1
    assert "FileNotFoundError: specs.mockupLibrary names docs/boardlib, which is no folder" in (
        done.stderr
    )


PNG = (
    b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (40).to_bytes(4, "big") + (30).to_bytes(4, "big")
)
PNG_BASE64 = base64.b64encode(PNG).decode()


def art(root: Path, rel: str) -> str:
    """Writes a PNG at `rel` of the project `root`. Gives `rel` as a Python literal."""
    file = root / rel
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(PNG)
    return json.dumps(rel)


def test_embeds_a_picture_in_base64_without_the_link_option(tmp_path: Path) -> None:
    skill = project(tmp_path, "")
    shot = art(tmp_path, "docs/specs/assets/shot.png")

    done = python(
        f"b = Board(10, 10); b.image({shot}, 1, 2, 3, 4); "
        f"b.crop({shot}, 1, 2, 3, 4, 5, 6, 7, 8); print(b.svg())",
        skill,
    )

    assert done.returncode == 0, done.stderr
    assert (
        f'<image href="data:image/png;base64,{PNG_BASE64}" x="1" y="2" width="3" height="4" '
        'preserveAspectRatio="xMidYMid slice"/>'
        '<g><svg x="1" y="2" width="3" height="4" viewBox="5 6 7 8" '
        f'preserveAspectRatio="xMidYMin slice"><image href="data:image/png;base64,{PNG_BASE64}" '
        'width="40" height="30"/></svg></g></svg>'
    ) in done.stdout


def test_links_a_picture_by_its_path_from_the_folder_of_the_board(tmp_path: Path) -> None:
    skill = project(tmp_path, "")
    shot = art(tmp_path, "docs/specs/assets/art/my shot.png")

    done = python(
        f"b = Board(10, 10); b.image({shot}, 1, 2, 3, 4, link=True); "
        f"b.crop({shot}, 1, 2, 3, 4, 5, 6, 7, 8, link=True); "
        f"b.screenshot({shot}, 0, 0, link=True); "
        "print(b.save('docs/specs/assets/flow/board.svg').read_text())",
        skill,
    )

    assert done.returncode == 0, done.stderr
    assert "base64" not in done.stdout
    assert '<image href="../art/my%20shot.png" x="1" y="2" width="3" height="4" ' in done.stdout
    assert '<image href="../art/my%20shot.png" width="40" height="30"/>' in done.stdout
    assert done.stdout.count('href="../art/my%20shot.png"') == 3


def test_writes_the_path_of_a_linked_picture_from_the_folder_that_svg_gets(tmp_path: Path) -> None:
    skill = project(tmp_path, "")
    shot = art(tmp_path, "docs/specs/assets/shot.png")

    done = python(
        f"b = Board(10, 10); b.image({shot}, 0, 0, 4, 4, link=True); "
        "print(b.svg(folder='docs/specs/assets'))",
        skill,
    )

    assert done.returncode == 0, done.stderr
    assert '<image href="shot.png" ' in done.stdout


def test_refuses_the_svg_of_a_board_with_a_linked_picture_and_no_folder(tmp_path: Path) -> None:
    skill = project(tmp_path, "")
    shot = art(tmp_path, "docs/specs/assets/shot.png")

    done = python(f"b = Board(10, 10); b.image({shot}, 0, 0, 4, 4, link=True); b.svg()", skill)

    assert done.returncode == 1
    assert "ValueError: this board links a picture, so svg() needs folder=" in done.stderr


def test_refuses_a_linked_picture_outside_the_repository(tmp_path: Path) -> None:
    skill = project(tmp_path / "repo", "")
    (tmp_path / "shot.png").write_bytes(PNG)
    shot = json.dumps(str(tmp_path / "shot.png"))

    done = python(f"Board(10, 10).image({shot}, 0, 0, 4, 4, link=True)", skill)

    assert done.returncode == 1
    assert f"ValueError: {(tmp_path / 'shot.png').resolve()} is outside the repository" in (
        done.stderr
    )


def test_links_a_picture_of_a_spec_folder_that_a_link_puts_outside_the_repository(
    tmp_path: Path,
) -> None:
    root = tmp_path / "tree"
    skill = project(root, '[specs]\ndirs = ["private/specs"]\n')
    notes = tmp_path / "notes"
    (notes / "specs").mkdir(parents=True)
    (root / "private").symlink_to(notes, target_is_directory=True)
    shot = art(root, "private/specs/assets/flow/shot.png")

    done = python(
        f"b = Board(10, 10); b.image({shot}, 0, 0, 4, 4, link=True); "
        "print(b.save('private/specs/assets/flow/board.svg').read_text())",
        skill,
    )

    assert done.returncode == 0, done.stderr
    assert '<image href="shot.png" ' in done.stdout
    assert (notes / "specs/assets/flow/board.svg").is_file()


def test_finds_the_project_above_a_nested_notes_repository_in_the_script_template(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    project(root, "")
    git(tmp_path, "init", "--quiet", str(root / "private"))
    template = (SKILL / "boards.py").read_text(encoding="utf-8").split("\n")[3:9]
    script = root / "private" / "specs" / "assets" / "flow-boards.py"
    script.parent.mkdir(parents=True)
    script.write_text("\n".join(line[4:] for line in template) + "\nprint(ROOT)\n")

    done = subprocess.run(
        [sys.executable, "-B", str(script)], capture_output=True, text=True, check=False
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout == f"{root}\n"


def test_refuses_a_linked_picture_that_does_not_exist(tmp_path: Path) -> None:
    skill = project(tmp_path, "")

    done = python("Board(10, 10).image('docs/shot.png', 0, 0, 4, 4, link=True)", skill)

    assert done.returncode == 1
    assert "FileNotFoundError: [Errno 2] No such file or directory" in done.stderr
    assert "docs/shot.png" in done.stderr


def test_shows_a_linked_picture_of_a_board_on_the_spec_page_as_a_data_uri(tmp_path: Path) -> None:
    skill = project(tmp_path, "")
    shot = art(tmp_path, "docs/specs/assets/2026-01-01-flow/today phone.png")

    done = python(
        f"b = Board(10, 10); b.image({shot}, 0, 0, 4, 4, link=True); "
        f"b.crop({shot}, 0, 0, 4, 4, 0, 0, 4, 4, link=True); "
        "b.save('docs/specs/assets/2026-01-01-flow/phone.svg')",
        skill,
    )
    uri = page_source(tmp_path, "docs/specs", "assets/2026-01-01-flow/phone.svg")

    assert done.returncode == 0, done.stderr
    assert uri is not None
    board = base64.b64decode(uri.partition(",")[2]).decode("utf-8")
    assert board.count(f'<image href="data:image/png;base64,{PNG_BASE64}"') == 2
    assert "today" not in board


def test_writes_linked_picture_bytes_once_beside_the_board_and_links_them_each_time(
    tmp_path: Path,
) -> None:
    skill = project(tmp_path, "")
    name = f"{hashlib.sha256(PNG).hexdigest()}.png"

    done = python(
        f"data = {PNG!r}; b = Board(10, 10); b.image(data, 0, 0, 4, 4, link=True); "
        "b.image(data, 5, 5, 4, 4, link=True); b.crop(data, 0, 0, 4, 4, 0, 0, 4, 4, link=True); "
        "print(b.save('docs/specs/assets/flow/board.svg').read_text())",
        skill,
    )

    assert done.returncode == 0, done.stderr
    assert "base64" not in done.stdout
    assert done.stdout.count(f'<image href="{name}" ') == 3
    folder = tmp_path / "docs/specs/assets/flow"
    assert sorted(p.name for p in folder.iterdir()) == sorted([name, "board.svg"])
    assert (folder / name).read_bytes() == PNG


def test_embeds_picture_bytes_in_base64_with_the_type_of_their_signature() -> None:
    jpeg = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + bytes(12)

    done = python(f"b = Board(10, 10); b.image({jpeg!r}, 1, 2, 3, 4); print(b.svg())")

    assert done.returncode == 0, done.stderr
    assert f'<image href="data:image/jpeg;base64,{base64.b64encode(jpeg).decode()}" ' in (
        done.stdout
    )


def test_refuses_picture_bytes_of_an_unknown_signature_with_the_first_bytes_in_hex() -> None:
    done = python("Board(10, 10).image(b'BM6 not a picture', 0, 0, 4, 4, link=True)")

    assert done.returncode == 1
    start = b"BM6 not a pictur".hex()
    assert f"ValueError: unknown picture signature: the bytes start {start}" in done.stderr


def test_keeps_the_top_of_a_picture_with_top_alignment_and_ignores_it_with_meet() -> None:
    done = python(
        f"b = Board(10, 10); b.image({PNG!r}, 0, 0, 4, 4, align='top'); "
        f"b.image({PNG!r}, 0, 0, 4, 4, fit='meet', align='top'); print(b.svg())"
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.count('preserveAspectRatio="xMidYMin slice"') == 1
    assert done.stdout.count('preserveAspectRatio="xMidYMid meet"') == 1


def test_refuses_an_image_align_other_than_center_and_top() -> None:
    done = python(f"Board(10, 10).image({PNG!r}, 0, 0, 4, 4, align='bottom')")

    assert done.returncode == 1
    assert "ValueError: unknown image align 'bottom': center, top" in done.stderr


def test_draws_a_blurred_picture_scaled_about_the_box_centre_with_one_filter_per_blur() -> None:
    done = python(
        f"b = Board(200, 200); b.blurred({PNG!r}, 10, 20, 100, 50, 8, 1.2); "
        f"b.blurred({PNG!r}, 0, 0, 10, 10, 8); b.blurred({PNG!r}, 0, 0, 10, 10, 4); "
        "print(b.svg())"
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.count("<feGaussianBlur ") == 2
    assert '<filter id="blur1"><feGaussianBlur stdDeviation="8" ' in done.stdout
    assert '<filter id="blur4"><feGaussianBlur stdDeviation="4" ' in done.stdout
    assert (
        '<g clip-path="url(#clip2)"><image href="data:image/png;base64,'
        f'{PNG_BASE64}" x="0" y="15" width="120" height="60" '
        'preserveAspectRatio="xMidYMid slice" filter="url(#blur1)"/></g>'
    ) in done.stdout
    assert done.stdout.count('filter="url(#blur1)"') == 2
