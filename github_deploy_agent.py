#!/usr/bin/env python3
"""
GitHub Deployment Agent — Autonomous Project Publisher
Deploy any local project to GitHub in minutes with zero manual steps.
"""

import os
import sys
import re
import json
import time
import shutil
import random
import textwrap
import subprocess
import threading
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

try:
    import requests
except ImportError:
    print("Installing required package: requests...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "requests", "-q"])
    import requests

try:
    from colorama import init, Fore, Back, Style
    init(convert=True)
except ImportError:
    # Fallback if colorama not available
    class Fore:
        BLACK = '\033[30m'; RED = '\033[31m'; GREEN = '\033[32m'; YELLOW = '\033[33m'
        BLUE = '\033[34m'; MAGENTA = '\033[35m'; CYAN = '\033[36m'; WHITE = '\033[37m'
        RESET = '\033[39m'
    class Back:
        BLACK = '\033[40m'; RED = '\033[41m'; GREEN = '\033[42m'; YELLOW = '\033[43m'
        BLUE = '\033[44m'; MAGENTA = '\033[45m'; CYAN = '\033[46m'; WHITE = '\033[47m'
        RESET = '\033[49m'
    class Style:
        BRIGHT = '\033[1m'; DIM = '\033[2m'; NORMAL = '\033[22m'
        RESET_ALL = '\033[0m'
    init = lambda **kw: None
    init(convert=True)


# ──────────────────────────────────────────────────────────────────────────────
#  LOGGING & UI ENGINE
# ──────────────────────────────────────────────────────────────────────────────

class Logger:
    """Professional terminal logger with timestamps, colors, and progress animation."""

    def __init__(self):
        self.start_time = time.time()
        self.spinner_chars = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self.spinner_idx = 0
        self._spinner_running = False
        self._spinner_thread = None
        self._last_msg = ""
        self.width = shutil.get_terminal_size().columns

    def _ts(self):
        return datetime.now().strftime("%H:%M:%S")

    def _elapsed(self):
        elapsed = int(time.time() - self.start_time)
        m, s = divmod(elapsed, 60)
        return f"{m:02d}:{s:02d}"

    def _center(self, text, char="="):
        return f" {text} ".center(self.width, char)

    def _fit(self, text):
        if len(text) > self.width - 10:
            return text[:self.width - 13] + "..."
        return text

    def banner(self, text):
        print()
        print(f"{Fore.CYAN}{Style.BRIGHT}{self._center(text, '★')}{Style.RESET_ALL}")
        print()

    def step(self, step_num, total, text):
        print(f"  {Fore.BLUE}▸{Style.RESET_ALL} Step {step_num}/{total}  {Fore.WHITE}{self._fit(text)}{Style.RESET_ALL}")
        print(f"    {Fore.BLACK}{Style.DIM}{'─' * min(self.width - 4, 60)}{Style.RESET_ALL}")

    def info(self, text):
        print(f"  {Fore.CYAN}ℹ{Style.RESET_ALL}  {self._fit(text)}")

    def success(self, text):
        print(f"  {Fore.GREEN}✔{Style.RESET_ALL}  {self._fit(text)}")

    def warning(self, text):
        print(f"  {Fore.YELLOW}⚠{Style.RESET_ALL}  {self._fit(text)}")

    def error(self, text):
        print(f"  {Fore.RED}✘{Style.RESET_ALL}  {self._fit(text)}")

    def detail(self, label, value, color=Fore.WHITE):
        print(f"    {Fore.BLACK}{Style.DIM}│{Style.RESET_ALL} {label}: {color}{Style.BRIGHT}{value}{Style.RESET_ALL}")

    def sep(self):
        print(f"  {Fore.BLACK}{Style.DIM}{'─' * min(self.width - 4, 60)}{Style.RESET_ALL}")

    def blank(self):
        print()

    def start_spinner(self, text):
        self._last_msg = text
        self._spinner_running = True
        self._spinner_thread = threading.Thread(target=self._spin, daemon=True)
        self._spinner_thread.start()

    def _spin(self):
        while self._spinner_running:
            c = self.spinner_chars[self.spinner_idx % len(self.spinner_chars)]
            sys.stdout.write(f"\r  {Fore.YELLOW}{c}{Style.RESET_ALL}  {self._fit(self._last_msg)}  {Fore.BLACK}{Style.DIM}[{self._elapsed()}]{Style.RESET_ALL} ")
            sys.stdout.flush()
            self.spinner_idx += 1
            time.sleep(0.08)

    def stop_spinner(self, success=True):
        self._spinner_running = False
        if self._spinner_thread:
            self._spinner_thread.join(0.5)
        icon = f"{Fore.GREEN}✔{Style.RESET_ALL}" if success else f"{Fore.RED}✘{Style.RESET_ALL}"
        sys.stdout.write(f"\r  {icon}  {self._fit(self._last_msg)}  {Fore.BLACK}{Style.DIM}[{self._elapsed()}]{Style.RESET_ALL} ")
        sys.stdout.write("\n")
        sys.stdout.flush()

    def progress_bar(self, current, total, prefix="", suffix=""):
        bar_len = min(40, self.width - 30)
        filled = int(round(bar_len * current / float(total)))
        bar = f"{Fore.GREEN}{'▓' * filled}{Fore.BLACK}{'░' * (bar_len - filled)}{Style.RESET_ALL}"
        pct = 100 * current / float(total)
        print(f"\r  {bar}  {pct:5.1f}%  {Fore.WHITE}{self._fit(prefix)}{Style.RESET_ALL} {suffix}", end="")
        if current >= total:
            print()
        sys.stdout.flush()

    def status_card(self, items):
        """items: list of (label, value, color)"""
        print(f"  {Fore.BLACK}{Style.DIM}{'┌' + '─' * (self.width - 6) + '┐'}{Style.RESET_ALL}")
        for label, value, color in items:
            val_str = self._fit(str(value))
            print(f"  {Fore.BLACK}{Style.DIM}│{Style.RESET_ALL} {Fore.CYAN}{label}:{Style.RESET_ALL} {color}{Style.BRIGHT}{val_str}{Style.RESET_ALL}{' ' * max(0, self.width - 10 - len(label) - len(val_str))}{Fore.BLACK}{Style.DIM}│{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'└' + '─' * (self.width - 6) + '┘'}{Style.RESET_ALL}")

    def table(self, headers, rows):
        col_widths = [max(len(str(h)), max((len(str(r[i])) for r in rows), default=0)) for i, h in enumerate(headers)]
        total = sum(col_widths) + len(headers) * 3 + 1
        sep = f"  {Fore.BLACK}{Style.DIM}{'─' * min(total, self.width - 4)}{Style.RESET_ALL}"
        header = "  " + " ┃ ".join(f"{Fore.CYAN}{h:<{col_widths[i]}}{Style.RESET_ALL}" for i, h in enumerate(headers))
        print(sep)
        print(header)
        print(sep)
        for row in rows:
            line = "  " + " ┃ ".join(f"{Fore.WHITE}{str(row[i]):<{col_widths[i]}}{Style.RESET_ALL}" for i in range(len(headers)))
            print(line)
        print(sep)

    def celebrate(self, repo_url, repo_name, description, topics, summary):
        """Full confetti celebration screen."""
        os.system('cls' if os.name == 'nt' else 'clear')
        confetti_chars = ["✦", "★", "♦", "♥", "●", "◆", "⬟", "⬢", "❖", "✿", "❀", "✧", "⬥", "⬟"]
        colors = [Fore.RED, Fore.GREEN, Fore.YELLOW, Fore.BLUE, Fore.MAGENTA, Fore.CYAN, Fore.WHITE]

        # Confetti rain
        for _ in range(3):
            print()
            line = ""
            for _ in range(self.width):
                if random.random() < 0.08:
                    line += random.choice(colors) + random.choice(confetti_chars) + Style.RESET_ALL
                else:
                    line += " "
            print(line)

        # Main celebration box
        box_width = min(70, self.width - 4)
        print()
        print(f"  {Fore.BLACK}{Style.DIM}{'╔' + '═' * box_width + '╗'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'🎉  ' + Fore.GREEN + Style.BRIGHT + 'DEPLOYMENT SUCCESSFUL!' + Style.RESET_ALL + '  🎉':^{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {Fore.CYAN + '📦  Repository:' + Style.RESET_ALL + '  ' + Fore.WHITE + Style.BRIGHT + repo_name + Style.RESET_ALL + '':>{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {Fore.CYAN + '🔗  URL:' + Style.RESET_ALL + '          ' + Fore.GREEN + repo_url + Style.RESET_ALL + '':>{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{box_width}} {'║'}{Style.RESET_ALL}")

        if description:
            wrapped = textwrap.wrap(description, box_width - 4)
            print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {Fore.CYAN + '📝  Description:' + Style.RESET_ALL + '':>{box_width}} {'║'}{Style.RESET_ALL}")
            for line in wrapped:
                print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'    ' + Fore.WHITE + line + Style.RESET_ALL:>{box_width}} {'║'}{Style.RESET_ALL}")

        if topics:
            print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{box_width}} {'║'}{Style.RESET_ALL}")
            topic_tags = " ".join(f"{Fore.MAGENTA}#{t}{Style.RESET_ALL}" for t in topics[:12])
            print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {Fore.CYAN + '🏷️  Topics:' + Style.RESET_ALL + '       ' + topic_tags + '':>{box_width}} {'║'}{Style.RESET_ALL}")

        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'📋  Summary:':>{box_width}} {'║'}{Style.RESET_ALL}")
        for s_line in summary:
            print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'  • ' + Fore.WHITE + s_line + Style.RESET_ALL:>{box_width}} {'║'}{Style.RESET_ALL}")

        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {Fore.GREEN + Style.BRIGHT + '✨  Built with ❤️  by GitHub Deployment Agent' + Style.RESET_ALL:^{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{box_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'╚' + '═' * box_width + '╝'}{Style.RESET_ALL}")
        print()

        # More confetti
        for _ in range(2):
            line = ""
            for _ in range(self.width):
                if random.random() < 0.06:
                    line += random.choice(colors) + random.choice(confetti_chars) + Style.RESET_ALL
                else:
                    line += " "
            print(line)

        print(f"\n  {Fore.GREEN}Press Enter to open the repository in your browser, or type 'q' to quit.{Style.RESET_ALL} ")
        choice = input().strip().lower()
        if choice != 'q':
            webbrowser.open(repo_url)


log = Logger()

# ──────────────────────────────────────────────────────────────────────────────
#  GITHUB PROFILE FETCHER
# ──────────────────────────────────────────────────────────────────────────────

def fetch_github_profile(username):
    """Fetch GitHub user profile data."""
    headers = {"Accept": "application/vnd.github.v3+json"}
    try:
        resp = requests.get(f"https://api.github.com/users/{username}", headers=headers, timeout=15)
        if resp.status_code == 200:
            return resp.json()
        else:
            log.warning(f"Could not fetch GitHub profile for '{username}' (HTTP {resp.status_code})")
            return None
    except Exception as e:
        log.warning(f"GitHub profile fetch failed: {e}")
        return None


def extract_username(input_str):
    """Extract GitHub username from URL or raw input."""
    input_str = input_str.strip()
    # Remove @ prefix
    if input_str.startswith("@"):
        return input_str[1:]
    # Try to parse as URL
    parsed = urlparse(input_str)
    if parsed.netloc and "github" in parsed.netloc:
        path = parsed.path.strip("/")
        return path.split("/")[0]
    # Assume it's already a username
    return input_str


# ──────────────────────────────────────────────────────────────────────────────
#  PROJECT ANALYZER
# ──────────────────────────────────────────────────────────────────────────────

class ProjectAnalyzer:
    """Deeply analyzes a project directory to understand its structure and stack."""

    FRAMEWORK_SIGNATURES = {
        "React": {"keywords": ["react", "jsx", "tsx"], "files": ["package.json"]},
        "Next.js": {"keywords": ["next"], "files": ["next.config.js", "next.config.mjs", "next.config.ts"]},
        "Vue.js": {"keywords": ["vue"], "files": ["vue.config.js"]},
        "Angular": {"keywords": ["@angular/core"], "files": ["angular.json"]},
        "Django": {"keywords": ["django"], "files": ["manage.py", "settings.py"]},
        "Flask": {"keywords": ["flask"], "files": ["app.py", "wsgi.py"]},
        "FastAPI": {"keywords": ["fastapi"], "files": ["main.py"]},
        "Node.js Express": {"keywords": ["express"], "files": ["app.js", "server.js", "index.js"]},
        "Python Script": {"keywords": [], "files": ["requirements.txt", "setup.py", "pyproject.toml"]},
        "Jupyter Notebook": {"keywords": [], "files": ["*.ipynb"]},
        "Static HTML/CSS/JS": {"keywords": [], "files": ["index.html"]},
        "Django REST": {"keywords": ["rest_framework", "djangorestframework"], "files": []},
        "Flutter": {"keywords": [], "files": ["pubspec.yaml"]},
        "Rust": {"keywords": [], "files": ["Cargo.toml"]},
        "Go": {"keywords": [], "files": ["go.mod"]},
        "Ruby on Rails": {"keywords": ["rails"], "files": ["Gemfile"]},
        "ASP.NET": {"keywords": [], "files": ["*.csproj", "*.sln"]},
        # Mobile frameworks
        "React Native": {"keywords": ["react-native", "expo"], "files": ["package.json", "app.json", "expo.json"]},
        "Capacitor": {"keywords": ["@capacitor/core"], "files": ["capacitor.config.json", "capacitor.config.ts"]},
        "Ionic": {"keywords": ["@ionic/angular", "@ionic/react", "@ionic/vue"], "files": ["ionic.config.json"]},
        "Android Native": {"keywords": [], "files": ["build.gradle", "build.gradle.kts", "settings.gradle"]},
        "iOS Native": {"keywords": [], "files": ["*.xcodeproj", "*.xcworkspace", "Podfile"]},
        # Desktop frameworks
        "Electron": {"keywords": ["electron"], "files": ["package.json", "electron-builder.json"]},
        "Tauri": {"keywords": ["tauri"], "files": ["tauri.conf.json", "Cargo.toml"]},
        # Backend frameworks
        "NestJS": {"keywords": ["@nestjs/core"], "files": ["nest-cli.json"]},
        "Fastify": {"keywords": ["fastify"], "files": ["package.json"]},
        "Koa": {"keywords": ["koa"], "files": ["package.json"]},
        "Hapi": {"keywords": ["@hapi/hapi"], "files": ["package.json"]},
        "Laravel": {"keywords": ["laravel"], "files": ["artisan", "composer.json"]},
        "Spring Boot": {"keywords": ["spring-boot"], "files": ["pom.xml", "build.gradle"]},
    }

    def __init__(self, project_path):
        self.path = Path(project_path).resolve()
        self.name = self.path.name
        self.files = []
        self.dirs = []
        self.package_json = {}
        self.requirements = []
        self.has_readme = False
        self.readme_content = ""
        self.has_gitignore = False
        self.has_license = False
        self.frameworks = []
        self.primary_framework = "Unknown"
        self.languages = {}
        self.entry_points = []
        self.total_files = 0
        self.total_dirs = 0
        self.project_size_kb = 0

    def analyze(self):
        log.start_spinner("Analyzing project structure...")

        # Walk the directory
        gitignore_patterns = []
        try:
            for root, dirs, files in os.walk(self.path):
                # Skip hidden dirs and node_modules
                dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', '__pycache__', 'venv', 'env', '.git', 'dist', 'build', '.next', 'target')]
                rel_root = Path(root).relative_to(self.path)
                for f in files:
                    rel_path = rel_root / f
                    self.files.append(str(rel_path))
                for d in dirs:
                    self.dirs.append(str(rel_root / d))
        except Exception as e:
            log.warning(f"Error walking directory: {e}")

        self.total_files = len(self.files)
        self.total_dirs = len(self.dirs)

        # Calculate total size
        total_bytes = 0
        for root, dirs, files in os.walk(self.path):
            for f in files:
                try:
                    total_bytes += os.path.getsize(os.path.join(root, f))
                except Exception:
                    pass
        self.project_size_kb = total_bytes / 1024

        # Check for key files
        self.has_readme = any(f.lower().startswith("readme") for f in self.files)
        self.has_gitignore = ".gitignore" in self.files
        self.has_license = any("license" in f.lower() for f in self.files)

        # Read package.json if exists
        pkg_path = self.path / "package.json"
        if pkg_path.exists():
            try:
                self.package_json = json.loads(pkg_path.read_text(encoding="utf-8"))
            except Exception:
                pass

        # Read requirements.txt if exists
        req_path = self.path / "requirements.txt"
        if req_path.exists():
            try:
                self.requirements = [l.strip() for l in req_path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
            except Exception:
                pass

        # Read existing README
        for f in self.files:
            if f.lower().startswith("readme"):
                try:
                    self.readme_content = (self.path / f).read_text(encoding="utf-8", errors="replace")
                except Exception:
                    pass
                break

        # Detect frameworks
        self._detect_frameworks()

        # Detect languages
        self._detect_languages()

        # Find entry points
        self._find_entry_points()

        log.stop_spinner(True)
        return self

    def _detect_frameworks(self):
        all_content = " ".join(self.files).lower()
        all_content += " " + json.dumps(self.package_json).lower()

        # Check package.json dependencies
        deps = ""
        if self.package_json:
            for key in ["dependencies", "devDependencies", "peerDependencies"]:
                if key in self.package_json:
                    deps += " ".join(self.package_json[key].keys()).lower() + " "

        search_text = all_content + " " + deps

        for framework, sig in self.FRAMEWORK_SIGNATURES.items():
            # Check for signature files
            for pattern in sig["files"]:
                if pattern.startswith("*"):
                    ext = pattern[1:]
                    if any(f.endswith(ext) for f in self.files):
                        if framework not in self.frameworks:
                            self.frameworks.append(framework)
                        break
                else:
                    if pattern in self.files:
                        if framework not in self.frameworks:
                            self.frameworks.append(framework)
                        break
            else:
                # Check keywords
                for kw in sig["keywords"]:
                    if kw.lower() in search_text:
                        if framework not in self.frameworks:
                            self.frameworks.append(framework)
                        break

        # Determine primary framework
        self.primary_framework = self.frameworks[0] if self.frameworks else "Unknown"

    def _detect_languages(self):
        ext_map = {
            ".py": "Python", ".js": "JavaScript", ".jsx": "React JSX",
            ".ts": "TypeScript", ".tsx": "React TSX", ".html": "HTML",
            ".css": "CSS", ".scss": "SCSS", ".json": "JSON",
            ".md": "Markdown", ".yml": "YAML", ".yaml": "YAML",
            ".sql": "SQL", ".sh": "Shell", ".bat": "Batch",
            ".ipynb": "Jupyter Notebook", ".cpp": "C++", ".c": "C",
            ".h": "C Header", ".java": "Java", ".rs": "Rust",
            ".go": "Go", ".rb": "Ruby", ".php": "PHP",
            ".swift": "Swift", ".kt": "Kotlin", ".dart": "Dart",
            ".vue": "Vue", ".svelte": "Svelte", ".astro": "Astro",
        }
        counts = {}
        for f in self.files:
            ext = "." + f.split(".")[-1] if "." in f else ""
            lang = ext_map.get(ext, ext[1:] if ext else "Unknown")
            counts[lang] = counts.get(lang, 0) + 1

        # Sort by count desc
        self.languages = dict(sorted(counts.items(), key=lambda x: -x[1]))

    def _find_entry_points(self):
        candidates = [
            "index.html", "index.js", "index.ts", "app.js", "app.ts",
            "server.js", "server.ts", "main.py", "app.py", "manage.py",
            "next.config.js", "next.config.mjs", "next.config.ts",
            "package.json", "Dockerfile", "docker-compose.yml",
        ]
        for c in candidates:
            if c in self.files:
                self.entry_points.append(c)
        # Also check pyproject.toml
        if "pyproject.toml" in self.files:
            self.entry_points.append("pyproject.toml")

    def get_summary(self):
        lang_str = ", ".join(list(self.languages.keys())[:5])
        framework_str = ", ".join(self.frameworks) if self.frameworks else "None detected"
        return {
            "name": self.name,
            "path": str(self.path),
            "files": self.total_files,
            "dirs": self.total_dirs,
            "size": f"{self.project_size_kb:.1f} KB",
            "languages": lang_str,
            "frameworks": framework_str,
            "entry_points": ", ".join(self.entry_points) if self.entry_points else "None",
            "has_readme": self.has_readme,
            "has_gitignore": self.has_gitignore,
            "has_license": self.has_license,
        }


# ──────────────────────────────────────────────────────────────────────────────
#  README GENERATOR
# ──────────────────────────────────────────────────────────────────────────────

def generate_readme(project, github_username, profile_data=None):
    """Generate a professional README.md based on project analysis."""

    project_name = project.name
    description = f"A {project.primary_framework} project built with {', '.join(list(project.languages.keys())[:3])}."

    # Get GitHub profile info
    gh_name = profile_data.get("name") if profile_data else None
    gh_bio = profile_data.get("bio") if profile_data else None
    gh_location = profile_data.get("location") if profile_data else None
    gh_blog = profile_data.get("blog") if profile_data else None
    gh_avatar = profile_data.get("avatar_url") if profile_data else None
    gh_repos = profile_data.get("public_repos") if profile_data else None
    gh_followers = profile_data.get("followers") if profile_data else None

    developer_name = gh_name or github_username
    developer_bio = gh_bio or "Full-stack developer passionate about building innovative solutions."

    # Features list based on project structure
    features = [
        f"Built with {project.primary_framework}",
        f"Clean, modular {', '.join(list(project.languages.keys())[:3])} codebase",
    ]
    if project.package_json:
        features.append("Modern JavaScript/Node.js tooling")
    if project.requirements:
        features.append(f"Python dependencies ({len(project.requirements)} packages)")
    if project.has_gitignore:
        features.append("Production-ready .gitignore configuration")
    features.append("Fully documented and easy to set up")
    if len(project.files) > 10:
        features.append("Well-organized project structure")
    if project.entry_points:
        features.append(f"Entry point: {project.entry_points[0]}")

    # Installation steps based on stack
    install_steps = []
    if project.primary_framework in ["React", "Next.js", "Vue.js", "Angular"] or project.package_json:
        install_steps.append("```bash\n# Clone the repository\ngit clone https://github.com/" + github_username + "/" + project_name.lower().replace(" ", "-") + ".git\ncd " + project_name.lower().replace(" ", "-") + "\n\n# Install dependencies\nnpm install\n\n# Start the development server\nnpm run dev\n```")
    elif project.primary_framework in ["Django", "Flask", "FastAPI"] or any(f.endswith(".py") for f in project.files):
        install_steps.append("```bash\n# Clone the repository\ngit clone https://github.com/" + github_username + "/" + project_name.lower().replace(" ", "-") + ".git\ncd " + project_name.lower().replace(" ", "-") + "\n\n# Create virtual environment\npython -m venv venv\nsource venv/bin/activate  # On Windows: venv\\Scripts\\activate\n\n# Install dependencies\npip install -r requirements.txt\n\n# Run the application\npython " + (project.entry_points[0] if project.entry_points else "main.py") + "\n```")
    else:
        install_steps.append("```bash\n# Clone the repository\ngit clone https://github.com/" + github_username + "/" + project_name.lower().replace(" ", "-") + ".git\ncd " + project_name.lower().replace(" ", "-") + "\n\n# Open in your preferred editor\ncode .\n```")

    return f"""<div align="center">

<img src="{gh_avatar or 'https://raw.githubusercontent.com/' + github_username + '/' + github_username + '/master/assets/banner.png'}" alt="Banner" width="100%" style="border-radius: 10px;" />

# {project_name}

> *{description}*

<p align="center">
  <img src="https://img.shields.io/badge/version-1.0.0-blue.svg?style=for-the-badge" alt="Version" />
  <img src="https://img.shields.io/badge/{project.primary_framework.replace(' ', '%20')}-blueviolet?style=for-the-badge&logo={project.primary_framework.lower().replace(' ', '')}&logoColor=white" alt="{project.primary_framework}" />
  <img src="https://img.shields.io/github/license/{github_username}/{project_name.lower().replace(' ', '-')}?style=for-the-badge" alt="License" />
  <img src="https://img.shields.io/github/stars/{github_username}/{project_name.lower().replace(' ', '-')}?style=for-the-badge" alt="Stars" />
  <img src="https://img.shields.io/github/forks/{github_username}/{project_name.lower().replace(' ', '-')}?style=for-the-badge" alt="Forks" />
</p>

</div>

---

## 📋 Table of Contents

- [✨ Features](#-features)
- [🛠️ Tech Stack](#️-tech-stack)
- [🚀 Getting Started](#-getting-started)
- [📦 Installation](#-installation)
- [💻 Usage](#-usage)
- [📁 Project Structure](#-project-structure)
- [🧪 Running Tests](#-running-tests)
- [🤝 Contributing](#-contributing)
- [📄 License](#-license)
- [👤 Developer](#-developer)

---

## ✨ Features

{chr(10).join(f"- **{f}**" for f in features)}

---

## 🛠️ Tech Stack

<div align="center">

| Category | Technology |
|----------|-----------|
| **Language(s)** | {', '.join(f'`{l}`' for l in list(project.languages.keys())[:5])} |
| **Framework** | `{project.primary_framework}` |
| **Entry Point** | `{project.entry_points[0] if project.entry_points else "N/A"}` |
| **Total Files** | `{project.total_files}` |
| **Project Size** | `{project.project_size_kb:.1f} KB` |

</div>

---

## 🚀 Getting Started

Follow these steps to set up the project locally.

### Prerequisites

- [Git](https://git-scm.com/) installed
- Appropriate runtime environment for the stack
- A code editor (VS Code recommended)

### 📦 Installation

{install_steps[0]}

---

## 💻 Usage

{_generate_usage(project, project_name, github_username)}

---

## 📁 Project Structure

```
{_generate_tree(project.path, max_depth=2)}
```

---

## 🧪 Running Tests

```bash
# Run tests (if applicable)
{_generate_test_command(project)}
```

---

## 🤝 Contributing

Contributions are welcome! Please follow these steps:

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add some amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

Please ensure your code follows the existing style and all tests pass.

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## 👤 Developer

<div align="center">
  <table>
    <tr>
      <td align="center">
        <img src="{gh_avatar or 'https://github.com/' + github_username + '.png'}" width="100px" alt="{developer_name}" style="border-radius: 50%;" /><br />
        <sub><b>{developer_name}</b></sub>
      </td>
    </tr>
  </table>
</div>

<div align="center">
  <p>
    <strong>{developer_bio}</strong>
  </p>
  <p>
    {f'📍 {gh_location}' if gh_location else ''}
    {' | ' if gh_location and gh_blog else ''}
    {f'🔗 [{gh_blog}]({gh_blog})' if gh_blog else ''}
  </p>
  <p>
    {f'📊 **{gh_repos}** public repositories' if gh_repos else ''}
    {f' | ⭐ **{gh_followers}** followers' if gh_followers else ''}
  </p>
  <p>
    <a href="https://github.com/{github_username}"><img src="https://img.shields.io/badge/GitHub-{github_username}-blue?style=for-the-badge&logo=github" alt="GitHub" /></a>
  </p>
</div>

---

<div align="center">
  <sub>Built with ❤️ using <a href="https://github.com/{github_username}/{project_name.lower().replace(' ', '-')}">GitHub Deployment Agent</a></sub>
</div>
"""


def _generate_usage(project, project_name, github_username):
    """Generate usage instructions based on project type."""
    if project.package_json and "scripts" in project.package_json:
        scripts = project.package_json["scripts"]
        cmds = "\n".join(f"- `npm run {k}` — {v}" for k, v in list(scripts.items())[:5])
        return f"```bash\n# Development\nnpm run dev\n\n# Build\nnpm run build\n\n# Production\nnpm start\n```\n\nAvailable scripts:\n{cmds}"
    return "```bash\n# Run the application\npython " + (project.entry_points[0] if project.entry_points else "main.py") + "\n```"


def _generate_test_command(project):
    """Generate test command based on project type."""
    if project.package_json and "scripts" in project.package_json:
        s = project.package_json["scripts"]
        if "test" in s:
            return "npm test"
    if "pytest" in " ".join(project.requirements):
        return "pytest"
    if "unittest" in " ".join(project.requirements):
        return "python -m unittest discover"
    return "echo 'No test framework detected. Add tests and run them accordingly.'"


def _generate_tree(path, max_depth=2):
    """Generate a tree-like structure of the project."""
    lines = []
    prefix = ""

    def walk(p, depth, prefix=""):
        if depth > max_depth:
            return
        try:
            entries = sorted([e for e in p.iterdir() if not e.name.startswith('.') and e.name not in ('node_modules', '__pycache__', 'venv', 'env', '.git', 'dist', 'build', '.next', 'target')])
        except Exception:
            return

        for i, entry in enumerate(entries):
            is_last = i == len(entries) - 1
            connector = "└── " if is_last else "├── "
            name = entry.name + "/" if entry.is_dir() else entry.name
            lines.append(f"{prefix}{connector}{name}")
            if entry.is_dir():
                ext = "    " if is_last else "│   "
                walk(entry, depth + 1, prefix + ext)

    walk(path, 0)
    if not lines:
        lines.append("(empty or no visible entries)")
    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────────
#  .GITIGNORE GENERATOR
# ──────────────────────────────────────────────────────────────────────────────

def generate_gitignore(project):
    """Generate a comprehensive .gitignore based on project type."""
    ignores = [
        "# Created by GitHub Deployment Agent",
        "",
        "# OS files",
        ".DS_Store",
        "Thumbs.db",
        "Desktop.ini",
        "*.swp",
        "*.swo",
        "*~",
        "",
        "# IDE",
        ".idea/",
        ".vscode/",
        "*.sublime-project",
        "*.sublime-workspace",
        ".project",
        ".settings/",
        "",
    ]

    # Python ignores
    if any(f.endswith(".py") for f in project.files):
        ignores.extend([
            "# Python",
            "__pycache__/",
            "*.py[cod]",
            "*.so",
            ".Python",
            "env/",
            "venv/",
            ".venv/",
            "pip-log.txt",
            "pip-delete-this-directory.txt",
            ".tox/",
            ".coverage",
            ".coverage.*",
            "nosetests.xml",
            "coverage.xml",
            "*.cover",
            ".hypothesis/",
            ".pytest_cache/",
            "*.egg-info/",
            "dist/",
            "build/",
            "*.egg",
            ".mypy_cache/",
            ".dmypy.json",
            "dmypy.json",
            "",
        ])

    # Node ignores
    if project.package_json:
        ignores.extend([
            "# Node.js",
            "node_modules/",
            "npm-debug.log*",
            "yarn-debug.log*",
            "yarn-error.log*",
            ".npm/",
            ".eslintcache",
            "*.tsbuildinfo",
            "",
        ])

    # Next.js specific
    if "next" in " ".join(project.frameworks).lower():
        ignores.extend([
            "# Next.js",
            ".next/",
            "out/",
            "",
        ])

    # Python data science
    if any(f.endswith(".ipynb") for f in project.files):
        ignores.extend([
            "# Jupyter Notebook",
            ".ipynb_checkpoints/",
            "",
            "# Data files",
            "*.csv",
            "*.json",
            "data/raw/",
        ])

    # Docker
    if "Dockerfile" in project.files:
        ignores.extend([
            "# Docker",
            ".docker/",
            "",
        ])

    ignores.extend([
        "# Environment files",
        ".env",
        ".env.local",
        ".env.*.local",
        "",
        "# Logs",
        "*.log",
        "",
        "# Secrets",
        "*.key",
        "*.pem",
        "*.crt",
        "config/credentials.yml.enc",
        "",
    ])

    return "\n".join(ignores)


# ──────────────────────────────────────────────────────────────────────────────
#  MIT LICENSE GENERATOR
# ──────────────────────────────────────────────────────────────────────────────

def generate_license(github_username, year=None):
    """Generate MIT License."""
    if year is None:
        year = datetime.now().year
    return f"""MIT License

Copyright (c) {year} {github_username}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


# ──────────────────────────────────────────────────────────────────────────────
#  REPO NAME GENERATOR
# ──────────────────────────────────────────────────────────────────────────────

def generate_repo_name(project, github_username):
    """Generate a clean, professional repository name based on project analysis."""
    name = project.name.lower()

    # Clean the name
    name = re.sub(r'[^a-z0-9\s-]', '', name)
    name = re.sub(r'\s+', '-', name.strip())
    name = re.sub(r'-+', '-', name)

    # If name is too generic, try to make it more specific
    generic_names = ["my-project", "project", "test", "app", "my-app", "demo", "sample", "new-project"]
    if name in generic_names or len(name) < 3:
        # Use primary framework + something distinctive
        framework_part = project.primary_framework.lower().replace(" ", "-").replace(".", "")
        lang_part = list(project.languages.keys())[0].lower() if project.languages else "project"
        # Powerful, impressive suffixes that boost developer profile
        powerful_suffixes = ["platform", "engine", "hub", "toolkit", "studio", "forge", "craft", "labs", "pro", "enterprise"]
        suffix = random.choice(powerful_suffixes)
        name = f"{framework_part}-{lang_part}-{suffix}"

    # Limit length
    if len(name) > 40:
        name = name[:40].rstrip("-")

    return name


# ──────────────────────────────────────────────────────────────────────────────
#  TOPICS & DESCRIPTION GENERATOR
# ──────────────────────────────────────────────────────────────────────────────

def generate_topics(project):
    """Generate up to 20 relevant GitHub topics/tags."""
    topics = set()

    # Add framework/language topics
    framework_map = {
        "React": "react", "Next.js": "nextjs", "Vue.js": "vue", "Angular": "angular",
        "Django": "django", "Flask": "flask", "FastAPI": "fastapi",
        "Node.js Express": "nodejs",
        "Python Script": "python", "Jupyter Notebook": "jupyter-notebook",
        "Static HTML/CSS/JS": "html", "Flutter": "flutter", "Rust": "rust",
        "Go": "go", "Ruby on Rails": "ruby-on-rails", "ASP.NET": "aspnet",
    }
    for fw in project.frameworks:
        if fw in framework_map:
            topics.add(framework_map[fw])

    # Add language topics
    lang_map = {
        "Python": "python", "JavaScript": "javascript", "TypeScript": "typescript",
        "HTML": "html", "CSS": "css", "Java": "java", "C++": "cpp",
        "Ruby": "ruby", "PHP": "php", "Swift": "swift", "Kotlin": "kotlin",
        "Go": "go", "Rust": "rust", "Dart": "dart", "C": "c",
    }
    for lang in project.languages:
        if lang in lang_map:
            topics.add(lang_map[lang])

    # Add generic topics
    if project.package_json:
        topics.add("npm")
    if any(f.endswith(".py") for f in project.files):
        topics.add("python3")
    if project.has_gitignore:
        topics.add("gitignore")
    if project.has_readme:
        topics.add("readme")
    if "next" in " ".join(project.frameworks).lower():
        topics.update(["react", "vercel", "ssr"])
    if "api" in project.name.lower():
        topics.add("api")
    if "machine" in project.name.lower() or "ml" in project.name.lower() or any(f.endswith(".ipynb") for f in project.files):
        topics.add("machine-learning")
    if "web" in project.name.lower():
        topics.add("web-development")
    if "data" in project.name.lower():
        topics.add("data-science")
    if "game" in project.name.lower():
        topics.add("game-development")

    # Add common tech topics (limit to 20)
    topics.add("open-source")
    topics.add("deployment")
    if len(topics) < 5:
        topics.add("beginner-friendly")
        topics.add("hacktoberfest")

    return sorted(list(topics))[:20]


def generate_description(project, repo_name):
    """Generate SEO-optimized description under 350 characters."""
    framework = project.primary_framework
    langs = ", ".join(list(project.languages.keys())[:3])
    total = project.total_files

    templates = [
        f"A {framework} project built with {langs}. Features {total} files in a clean, modular structure ready for production deployment.",
        f"{project.name} — a {framework} application using {langs}. Well-organized codebase with {total} files for scalable development.",
        f"Modern {framework} project leveraging {langs}. Production-ready with clean architecture, comprehensive documentation, and easy setup.",
        f"Built with {framework} and {langs}, this project showcases best practices including modular design, documentation, and version control.",
    ]

    desc = random.choice(templates)
    if len(desc) > 350:
        desc = desc[:347] + "..."
    return desc


# ──────────────────────────────────────────────────────────────────────────────
#  GITHUB API
# ──────────────────────────────────────────────────────────────────────────────

class GitHubAPI:
    """Interact with GitHub REST API."""

    def __init__(self, token):
        self.token = token
        self.base = "https://api.github.com"
        self.headers = {
            "Accept": "application/vnd.github.v3+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "GitHub-Deployment-Agent/2.0",
        }
        self.username = None
        self._verify_token()

    def _request_with_retry(self, method, url, max_retries=3, **kwargs):
        """Make HTTP request with automatic retry on network errors."""
        # Merge headers from kwargs with self.headers
        headers = {**self.headers, **kwargs.pop("headers", {})}
        last_err = None
        for attempt in range(max_retries):
            try:
                resp = requests.request(method, url, headers=headers, timeout=30, **kwargs)
                return resp
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, requests.exceptions.SSLError) as e:
                last_err = e
                if attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 2
                    log.warning(f"Network error (attempt {attempt + 1}/{max_retries}): {e}")
                    log.info(f"Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    raise Exception(f"Network error after {max_retries} attempts: {e}")

    def _verify_token(self):
        resp = requests.get(f"{self.base}/user", headers=self.headers, timeout=15)
        if resp.status_code == 200:
            self.username = resp.json()["login"]
            log.success(f"Authenticated as {Fore.CYAN}{self.username}{Style.RESET_ALL}")
        else:
            raise Exception(f"GitHub authentication failed (HTTP {resp.status_code}): {resp.text}")

    def create_repo(self, name, description, private=False, topics=None):
        """Create a new repository on GitHub."""
        data = {
            "name": name,
            "description": description,
            "private": private,
            "auto_init": False,
            "has_issues": True,
            "has_projects": True,
            "has_wiki": True,
        }

        resp = self._request_with_retry("POST", f"{self.base}/user/repos", json=data)
        if resp.status_code == 201:
            repo_data = resp.json()
            log.success(f"Repository created: {Fore.GREEN}{repo_data['html_url']}{Style.RESET_ALL}")

            # Add topics after creation
            if topics:
                self._add_topics(name, topics)

            return repo_data
        elif resp.status_code == 422:
            err = resp.json()
            if "already exists" in str(err):
                log.warning(f"Repository '{name}' already exists. Trying to use it...")
                # Get existing repo
                resp2 = self._request_with_retry("GET", f"{self.base}/repos/{self.username}/{name}")
                if resp2.status_code == 200:
                    return resp2.json()
            raise Exception(f"Repository creation failed: {err}")
        else:
            raise Exception(f"Repository creation failed (HTTP {resp.status_code}): {resp.text}")

    def _add_topics(self, repo_name, topics):
        """Add topics to a repository using the topics API."""
        url = f"{self.base}/repos/{self.username}/{repo_name}/topics"
        headers = {**self.headers, "Accept": "application/vnd.github.mercy-preview+json"}
        resp = self._request_with_retry("PUT", url, headers=headers, json={"names": topics})
        if resp.status_code == 200:
            log.success(f"Added {len(topics)} topics to repository")
        else:
            log.warning(f"Could not add topics: {resp.status_code}")

    def verify_repo(self, name):
        """Verify repository exists and is accessible."""
        resp = self._request_with_retry("GET", f"{self.base}/repos/{self.username}/{name}")
        if resp.status_code == 200:
            data = resp.json()
            return {
                "exists": True,
                "url": data["html_url"],
                "public": not data["private"],
                "name": data["full_name"],
                "description": data.get("description", ""),
                "topics": data.get("topics", []),
                "stars": data.get("stargazers_count", 0),
                "forks": data.get("forks_count", 0),
                "created_at": data.get("created_at", ""),
                "default_branch": data.get("default_branch", "main"),
            }
        return {"exists": False}

    def get_user_info(self):
        """Get authenticated user info."""
        resp = self._request_with_retry("GET", f"{self.base}/user")
        if resp.status_code == 200:
            return resp.json()
        return None


# ──────────────────────────────────────────────────────────────────────────────
#  GIT OPERATIONS
# ──────────────────────────────────────────────────────────────────────────────

class GitManager:
    """Manage git init, add, commit, push operations."""

    def __init__(self, repo_path):
        self.path = Path(repo_path)

    def _run(self, cmd, timeout=60):
        """Run a git command with proper error handling."""
        try:
            result = subprocess.run(
                cmd,
                cwd=str(self.path),
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=True,
            )
            return result.returncode == 0, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return False, "", "Command timed out"
        except Exception as e:
            return False, "", str(e)

    def is_git_repo(self):
        """Check if the directory is already a git repository."""
        ok, _, _ = self._run(["git", "rev-parse", "--git-dir"])
        return ok

    def init(self):
        """Initialize git repository."""
        ok, out, err = self._run(["git", "init"])
        if ok:
            log.success("Git repository initialized")
            return True
        log.error(f"Git init failed: {err}")
        return False

    def configure_user(self, name, email):
        """Configure git user for this repo."""
        self._run(["git", "config", "user.name", name])
        self._run(["git", "config", "user.email", email])

    def add_all(self):
        """Stage all files."""
        ok, out, err = self._run(["git", "add", "--all"])
        if ok:
            log.success("All files staged")
            return True
        log.error(f"Git add failed: {err}")
        return False

    def commit(self, message):
        """Create a commit."""
        ok, out, err = self._run(["git", "commit", "-m", message])
        if ok:
            log.success("Commit created")
            return True
        if "nothing to commit" in err.lower() or "nothing to commit" in out.lower():
            log.warning("Nothing to commit (all files already tracked)")
            return True
        log.error(f"Commit failed: {err}")
        return False

    def add_remote(self, remote_url):
        """Add remote origin."""
        # Remove existing origin if any
        self._run(["git", "remote", "remove", "origin"])
        ok, out, err = self._run(["git", "remote", "add", "origin", remote_url])
        if ok:
            log.success(f"Remote added: {remote_url}")
            return True
        log.error(f"Adding remote failed: {err}")
        return False

    def push(self, branch="main"):
        """Push to remote."""
        ok, out, err = self._run(["git", "push", "-u", "origin", branch], timeout=120)
        if ok:
            log.success(f"Pushed to {Fore.GREEN}origin/{branch}{Style.RESET_ALL}")
            return True
        if "have diverged" in err:
            log.warning("Branches have diverged, attempting force push...")
            ok2, _, err2 = self._run(["git", "push", "-u", "origin", branch, "--force"], timeout=120)
            if ok2:
                log.success("Force push successful")
                return True
            log.error(f"Force push failed: {err2}")
            return False
        log.error(f"Push failed: {err}")
        return False


# ──────────────────────────────────────────────────────────────────────────────
#  MAIN DEPLOYMENT ENGINE
# ──────────────────────────────────────────────────────────────────────────────

class DeploymentAgent:
    """The main deployment orchestrator."""

    TOTAL_STEPS = 8

    def __init__(self, project_path, github_username, github_token):
        self.project_path = Path(project_path).resolve()
        self.github_username = github_username
        self.github_token = github_token
        self.project = None
        self.gh = None
        self.git = None
        self.repo_name = None
        self.repo_description = None
        self.topics = None
        self.repo_data = None
        self.profile_data = None
        self.summary_items = []

    def run(self):
        """Execute the full deployment pipeline."""
        os.system('cls' if os.name == 'nt' else 'clear')

        # ─── BANNER ───
        self._show_intro_banner()

        # ─── STEP 1: Project Analysis ───
        log.banner("STEP 1 OF 8: PROJECT ANALYSIS")
        self.project = ProjectAnalyzer(self.project_path).analyze()
        self._show_project_card()
        self.summary_items.append(f"Analyzed project: {self.project.total_files} files, {', '.join(list(self.project.languages.keys())[:3])}")

        # ─── STEP 2: GitHub Profile ───
        log.banner("STEP 2 OF 8: GITHUB PROFILE")
        log.start_spinner("Fetching GitHub profile...")
        self.profile_data = fetch_github_profile(self.github_username)
        if self.profile_data:
            log.stop_spinner(True)
            self._show_profile_card()
        else:
            log.stop_spinner(False)
            log.warning("Proceeding without GitHub profile data")
        self.summary_items.append(f"Authenticated as @{self.github_username}")

        # ─── STEP 3: Generate Assets ───
        log.banner("STEP 3 OF 8: GENERATING ASSETS")
        self._generate_assets()

        # ─── STEP 4: Authenticate with GitHub ───
        log.banner("STEP 4 OF 8: GITHUB AUTHENTICATION")
        log.start_spinner("Connecting to GitHub API...")
        try:
            self.gh = GitHubAPI(self.github_token)
            log.stop_spinner(True)
        except Exception as e:
            log.stop_spinner(False)
            log.error(str(e))
            return False
        self.summary_items.append("Connected to GitHub API")

        # ─── STEP 5: Create Repository ───
        log.banner("STEP 5 OF 8: CREATE REPOSITORY")
        log.start_spinner(f"Creating repository '{self.repo_name}'...")
        try:
            self.repo_data = self.gh.create_repo(
                self.repo_name,
                self.repo_description,
                private=False,
                topics=self.topics
            )
            log.stop_spinner(True)
        except Exception as e:
            log.stop_spinner(False)
            log.error(f"Failed to create repository: {e}")
            return False
        self.summary_items.append(f"Created repository: {self.repo_name}")

        # ─── STEP 6: Git Operations ───
        log.banner("STEP 6 OF 8: GIT OPERATIONS")
        if not self._setup_git():
            return False
        self.summary_items.append("Initialized git and pushed code")

        # ─── STEP 7: Verification ───
        log.banner("STEP 7 OF 8: VERIFICATION")
        if not self._verify_deployment():
            return False
        self.summary_items.append("Deployment verified successfully")

        # ─── STEP 8: Celebration ───
        log.banner("STEP 8 OF 8: COMPLETED")
        self._celebrate()

        return True

    def _show_intro_banner(self):
        banner_width = min(80, shutil.get_terminal_size().columns)
        print()
        print(f"  {Fore.BLACK}{Style.DIM}{'╔' + '═' * banner_width + '╗'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{banner_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'🚀  ' + Fore.CYAN + Style.BRIGHT + 'GITHUB DEPLOYMENT AGENT' + Style.RESET_ALL + '  🚀':^{banner_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{banner_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {Fore.WHITE + 'Autonomous Project Publisher — Zero Manual Steps' + Style.RESET_ALL:^{banner_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{banner_width}} {'║'}{Style.RESET_ALL}")
        print(f"  {Fore.BLACK}{Style.DIM}{'╚' + '═' * banner_width + '╝'}{Style.RESET_ALL}")
        print()
        log.info(f"Target: {Fore.CYAN}{self.project_path}{Style.RESET_ALL}")
        log.info(f"GitHub: {Fore.CYAN}@{self.github_username}{Style.RESET_ALL}")
        log.info(f"Started at: {Fore.CYAN}{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}{Style.RESET_ALL}")
        print()

    def _show_project_card(self):
        s = self.project.get_summary()
        log.status_card([
            ("📁 Project", s["name"], Fore.WHITE),
            ("📄 Files", str(s["files"]), Fore.GREEN),
            ("📂 Directories", str(s["dirs"]), Fore.GREEN),
            ("📏 Size", s["size"], Fore.YELLOW),
            ("🔤 Languages", s["languages"], Fore.CYAN),
            ("🔧 Framework", s["frameworks"], Fore.MAGENTA),
            ("🚪 Entry", s["entry_points"], Fore.BLUE),
            ("📖 README", "✅ Present" if s["has_readme"] else "❌ Missing", Fore.GREEN if s["has_readme"] else Fore.RED),
            ("🔒 .gitignore", "✅ Present" if s["has_gitignore"] else "❌ Missing", Fore.GREEN if s["has_gitignore"] else Fore.RED),
            ("📜 License", "✅ Present" if s["has_license"] else "❌ Missing (will add)", Fore.GREEN if s["has_license"] else Fore.YELLOW),
        ])
        log.blank()

    def _show_profile_card(self):
        if self.profile_data:
            log.status_card([
                ("👤 Name", self.profile_data.get("name", "N/A"), Fore.CYAN),
                ("📍 Location", self.profile_data.get("location", "N/A"), Fore.YELLOW),
                ("📊 Public Repos", str(self.profile_data.get("public_repos", 0)), Fore.GREEN),
                ("⭐ Followers", str(self.profile_data.get("followers", 0)), Fore.GREEN),
            ])
            log.blank()

    def _generate_assets(self):
        """Generate README, .gitignore, license, repo name, topics, description."""

        # Generate README
        log.start_spinner("Generating professional README.md...")
        readme_content = generate_readme(self.project, self.github_username, self.profile_data)
        readme_path = self.project_path / "README.md"
        readme_path.write_text(readme_content, encoding="utf-8")
        log.stop_spinner(True)
        log.detail("README.md", f"{len(readme_content)} chars", Fore.GREEN)

        # Generate .gitignore
        if not self.project.has_gitignore:
            log.start_spinner("Creating .gitignore...")
            gitignore_content = generate_gitignore(self.project)
            gitignore_path = self.project_path / ".gitignore"
            gitignore_path.write_text(gitignore_content, encoding="utf-8")
            log.stop_spinner(True)
            log.detail(".gitignore", f"Created with {len([l for l in gitignore_content.splitlines() if l and not l.startswith('#')])} rules", Fore.GREEN)
        else:
            log.info(".gitignore already exists — keeping existing")

        # Generate License
        if not self.project.has_license:
            log.start_spinner("Adding MIT License...")
            license_content = generate_license(self.github_username)
            license_path = self.project_path / "LICENSE"
            license_path.write_text(license_content, encoding="utf-8")
            log.stop_spinner(True)
            log.detail("LICENSE", "MIT License added", Fore.GREEN)
        else:
            log.info("License already exists — keeping existing")

        # Generate repo name
        self.repo_name = generate_repo_name(self.project, self.github_username)
        log.success(f"Repository name: {Fore.CYAN}{self.repo_name}{Style.RESET_ALL}")

        # Generate description
        self.repo_description = generate_description(self.project, self.repo_name)
        desc_display = self.repo_description[:80] + ("..." if len(self.repo_description) > 80 else "")
        log.success(f"Description: {Fore.WHITE}{desc_display}{Style.RESET_ALL}")

        # Generate topics
        self.topics = generate_topics(self.project)
        topic_str = " ".join(f"{Fore.MAGENTA}#{t}{Style.RESET_ALL}" for t in self.topics)
        log.success(f"Topics ({len(self.topics)}): {topic_str}")

        log.blank()

    def _setup_git(self):
        """Set up git, commit, and push."""
        self.git = GitManager(self.project_path)

        # Check or init git
        if self.git.is_git_repo():
            log.info("Git repository already initialized")
        else:
            log.start_spinner("Initializing git repository...")
            self.git.init()
            log.stop_spinner(True)

        # Configure user
        gh_info = self.profile_data or {}
        git_name = gh_info.get("name") or self.github_username
        git_email = gh_info.get("email") or f"{self.github_username}@users.noreply.github.com"
        self.git.configure_user(git_name, git_email)
        log.detail("Git user", f"{git_name} <{git_email}>", Fore.GREEN)

        # Stage files
        log.start_spinner("Staging all files...")
        self.git.add_all()
        log.stop_spinner(True)

        # Commit
        commit_msg = f"🚀 Initial commit — {self.project.name}\n\nProject built with {self.project.primary_framework}. {len(self.project.files)} files deployed via GitHub Deployment Agent."
        log.start_spinner("Creating commit...")
        committed = self.git.commit(commit_msg)
        log.stop_spinner(committed)

        if not committed:
            # Try creating an initial empty commit
            log.warning("Attempting alternative commit approach...")
            ok, _, _ = self._run(["git", "commit", "--allow-empty", "-m", "🚀 Initial commit"])
            committed = ok

        # Add remote
        remote_url = f"https://github.com/{self.github_username}/{self.repo_name}.git"
        # Use token for authentication
        auth_remote = f"https://{self.github_username}:{self.github_token}@github.com/{self.github_username}/{self.repo_name}.git"

        # Use the auth remote for pushing
        log.start_spinner("Adding remote origin...")
        self.git.add_remote(auth_remote)
        log.stop_spinner(True)

        # Push
        log.start_spinner("Pushing to GitHub...")
        pushed = self.git.push("main")

        if not pushed:
            # Try master branch
            log.warning("Trying 'master' branch...")
            ok, _, _ = self._run(["git", "branch", "-m", "main", "master"])
            if ok:
                pushed = self.git.push("master")
            else:
                log.warning("Could not rename branch to 'master'")

        log.stop_spinner(pushed)

        if not pushed:
            log.error("Failed to push to GitHub. Check your token permissions.")
            return False

        # Update remote to clean URL (without token)
        self.git.add_remote(remote_url)
        return True

    def _run(self, cmd, timeout=60):
        """Run a shell command."""
        try:
            subprocess.run(cmd, cwd=str(self.project_path), capture_output=True, text=True, timeout=timeout, shell=True)
        except Exception:
            pass

    def _verify_deployment(self):
        """Verify the repository is live and accessible."""
        log.start_spinner("Verifying repository on GitHub...")
        time.sleep(2)  # Brief delay for GitHub to process

        try:
            result = self.gh.verify_repo(self.repo_name)
            log.stop_spinner(result["exists"])

            if result["exists"]:
                log.status_card([
                    ("✅ Status", "Repository is LIVE", Fore.GREEN),
                    ("🔗 URL", result["url"], Fore.GREEN),
                    ("🌐 Visibility", "Public" if result["public"] else "Private", Fore.GREEN),
                    ("📌 Branch", result["default_branch"], Fore.CYAN),
                    ("⭐ Stars", str(result["stars"]), Fore.YELLOW),
                    ("🍴 Forks", str(result["forks"]), Fore.YELLOW),
                ])
                log.blank()
                return True
            else:
                log.error("Repository verification failed — repo not found")
                return False
        except Exception as e:
            log.stop_spinner(False)
            log.error(f"Verification error: {e}")
            return False

    def _celebrate(self):
        """Show celebration screen."""
        log.celebrate(
            repo_url=self.repo_data["html_url"],
            repo_name=self.repo_data["full_name"],
            description=self.repo_description,
            topics=self.topics,
            summary=self.summary_items,
        )


# ──────────────────────────────────────────────────────────────────────────────
#  TOKEN INPUT HELPER
# ──────────────────────────────────────────────────────────────────────────────

def get_github_token():
    """Get GitHub token interactively with secure input."""
    print()
    print(f"  {Fore.YELLOW}{Style.BRIGHT}🔑 GitHub Personal Access Token Required{Style.RESET_ALL}")
    print(f"  {Fore.BLACK}{Style.DIM}{'─' * 50}{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}Create a token at: {Fore.CYAN}https://github.com/settings/tokens{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}Required scopes: {Fore.GREEN}repo, workflow, admin:public_key{Style.RESET_ALL}")
    print()
    print(f"  {Fore.YELLOW}Enter your token (input will not be shown):{Style.RESET_ALL} ")

    import getpass
    token = getpass.getpass("  > ")
    return token.strip()


# ──────────────────────────────────────────────────────────────────────────────
#  ENTRY POINT
# ──────────────────────────────────────────────────────────────────────────────

def main():
    """Main entry point."""
    os.system('cls' if os.name == 'nt' else 'clear')

    # Welcome
    width = shutil.get_terminal_size().columns
    print()
    print(f"  {Fore.BLACK}{Style.DIM}{'╔' + '═' * min(70, width - 2) + '╗'}{Style.RESET_ALL}")
    print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{min(68, width - 4)}} {'║'}{Style.RESET_ALL}")
    print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'🚀  ' + Fore.CYAN + Style.BRIGHT + 'GITHUB DEPLOYMENT AGENT' + Style.RESET_ALL + '  🚀':^{min(68, width - 4)}} {'║'}{Style.RESET_ALL}")
    print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{min(68, width - 4)}} {'║'}{Style.RESET_ALL}")
    print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {Fore.WHITE + 'Deploy any local project to GitHub — 100% autonomous' + Style.RESET_ALL:^{min(68, width - 4)}} {'║'}{Style.RESET_ALL}")
    print(f"  {Fore.BLACK}{Style.DIM}{'║'}{Style.RESET_ALL} {'':>{min(68, width - 4)}} {'║'}{Style.RESET_ALL}")
    print(f"  {Fore.BLACK}{Style.DIM}{'╚' + '═' * min(70, width - 2) + '╝'}{Style.RESET_ALL}")
    print()
    print(f"  {Fore.BLACK}{Style.DIM}{'─' * min(70, width - 2)}{Style.RESET_ALL}")
    print()

    # Get GitHub username
    print(f"  {Fore.CYAN}Step 1:{Style.RESET_ALL} Enter your GitHub {Style.BRIGHT}username{Style.RESET_ALL} or {Style.BRIGHT}profile URL{Style.RESET_ALL}")
    print(f"  {Fore.BLACK}  Example: john-doe  or  https://github.com/john-doe{Style.RESET_ALL}")
    print()
    gh_input = input(f"  {Fore.GREEN}> {Style.RESET_ALL}").strip()
    while not gh_input:
        gh_input = input(f"  {Fore.GREEN}> {Style.RESET_ALL}").strip()
    github_username = extract_username(gh_input)

    # Get project path
    print()
    print(f"  {Fore.CYAN}Step 2:{Style.RESET_ALL} Enter the {Style.BRIGHT}full path{Style.RESET_ALL} to your project folder")
    print(f"  {Fore.BLACK}  Example: C:\\Users\\You\\Projects\\my-app  or  ./my-project{Style.RESET_ALL}")
    print()
    project_path_input = input(f"  {Fore.GREEN}> {Style.RESET_ALL}").strip()
    while not project_path_input:
        project_path_input = input(f"  {Fore.GREEN}> {Style.RESET_ALL}").strip()

    # Resolve path
    project_path = Path(project_path_input).resolve()
    if not project_path.exists():
        print(f"\n  {Fore.RED}✘ Error: Path does not exist: {project_path}{Style.RESET_ALL}")
        return
    if not project_path.is_dir():
        print(f"\n  {Fore.RED}✘ Error: Path is not a directory: {project_path}{Style.RESET_ALL}")
        return

    # Get GitHub token
    github_token = get_github_token()
    if not github_token:
        print(f"\n  {Fore.RED}✘ Error: Token cannot be empty.{Style.RESET_ALL}")
        return

    # Confirm
    print()
    print(f"  {Fore.BLACK}{Style.DIM}{'─' * min(70, width - 2)}{Style.RESET_ALL}")
    print(f"  {Fore.YELLOW}Ready to deploy!{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}  GitHub:  {Fore.CYAN}@{github_username}{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}  Project: {Fore.CYAN}{project_path}{Style.RESET_ALL}")
    print()
    print(f"  {Fore.YELLOW}Press ENTER to start deployment, or Ctrl+C to cancel...{Style.RESET_ALL}")
    try:
        input(f"  {Fore.GREEN}> {Style.RESET_ALL}")
    except (KeyboardInterrupt, EOFError):
        print(f"\n  {Fore.YELLOW}Deployment cancelled.{Style.RESET_ALL}")
        return

    # Run deployment
    print()
    print(f"  {Fore.GREEN}{Style.BRIGHT}Starting deployment...{Style.RESET_ALL}")
    print()

    try:
        agent = DeploymentAgent(project_path, github_username, github_token)
        success = agent.run()
        if not success:
            print()
            print(f"  {Fore.RED}{Style.BRIGHT}✘ Deployment failed.{Style.RESET_ALL}")
            print(f"  {Fore.YELLOW}Check the errors above and try again.{Style.RESET_ALL}")
            print()
            input(f"  {Fore.YELLOW}Press Enter to exit...{Style.RESET_ALL}")
    except KeyboardInterrupt:
        print(f"\n\n  {Fore.YELLOW}⚠ Deployment interrupted by user.{Style.RESET_ALL}")
        print()
    except Exception as e:
        print(f"\n\n  {Fore.RED}{Style.BRIGHT}✘ Unexpected error:{Style.RESET_ALL} {e}")
        print()
        input(f"  {Fore.YELLOW}Press Enter to exit...{Style.RESET_ALL}")


if __name__ == "__main__":
    main()
