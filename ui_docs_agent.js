#!/usr/bin/env node
/**
 * UI Docs Agent — Autonomous UI Documentation & Screenshot Generator
 * 
 * Scans any web/mobile app project, renders all pages in multiple viewports,
 * captures high-quality screenshots, generates a demo GIF, and produces
 * a structured visual showcase package for GitHub README.
 * 
 * Usage:
 *   node ui_docs_agent.js /path/to/project [options]
 * 
 * Options:
 *   --port <num>       Dev server port (default: 3000)
 *   --output <dir>     Output directory (default: ./ui-docs)
 *   --url <url>        Direct URL instead of starting a dev server
 *   --build            Run build before capturing (npm run build)
 *   --serve            Serve build output instead of dev server
 *   --gif              Generate demo GIF (requires ffmpeg)
 *   --help             Show help
 * 
 * Prerequisites:
 *   npm install playwright         # Browser automation
 *   npm install sharp              # Image processing (optional)
 *   ffmpeg                         # GIF generation (optional)
 */

const fs = require('fs');
const path = require('path');
const { execSync, spawn } = require('child_process');

// ─── Config ───
const VIEWPORTS = {
  desktop:  { width: 1440, height: 900 },
  tablet:   { width: 768,  height: 1024 },
  mobile:   { width: 375,  height: 812 },
  wide:     { width: 1920, height: 1080 },
};

const ROUTE_PATTERNS = [
  'src/pages/**/*.{js,jsx,ts,tsx}',
  'src/routes/**/*.{js,jsx,ts,tsx}',
  'src/views/**/*.{js,jsx,ts,tsx}',
  'src/screens/**/*.{js,jsx,ts,tsx}',
  'pages/**/*.{js,jsx,ts,tsx}',
  'app/**/*.{js,jsx,ts,tsx}',
  'src/App.{js,jsx,ts,tsx}',
  'src/app.{js,jsx,ts,tsx}',
];

const SKIP_FILES = ['index', 'layout', '_app', '_document', '404', '500', 'loading', 'error'];

// ─── Helpers ───
function log(msg, icon = '▸') {
  const ts = `[${new Date().toLocaleTimeString()}]`;
  console.log(`${ts} ${icon} ${msg}`);
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

function findFiles(dir, pattern) {
  const results = [];
  const regex = new RegExp(pattern.replace(/\*\*/g, '.*').replace(/\*/g, '[^/]*'));
  function walk(d) {
    try {
      const entries = fs.readdirSync(d, { withFileTypes: true });
      for (const e of entries) {
        const p = path.join(d, e.name);
        if (e.isDirectory() && !e.name.startsWith('.') && e.name !== 'node_modules') walk(p);
        else if (e.isFile() && regex.test(p)) results.push(p);
      }
    } catch {}
  }
  walk(dir);
  return results;
}

function detectRoutes(projectDir) {
  log('Scanning project for routes/pages...', '🔍');
  const routes = new Set();
  const allFiles = [];

  // Collect all source files
  for (const pattern of ROUTE_PATTERNS) {
    const base = pattern.split('/**')[0];
    const globPattern = pattern.replace(/^src\//, '').replace(/^pages\//, '').replace(/^app\//, '');
    const files = findFiles(projectDir, pattern);
    allFiles.push(...files);
  }

  // Parse routes from file paths
  for (const file of allFiles) {
    const rel = path.relative(projectDir, file).replace(/\\/g, '/');
    let route = '';

    // Next.js pages router: pages/about.js -> /about
    const pagesMatch = rel.match(/^pages\/(.+)\.(js|jsx|ts|tsx)$/);
    if (pagesMatch) {
      route = '/' + pagesMatch[1].replace(/\/index$/, '').replace(/\[.*?\]/g, ':param');
    }

    // Next.js app router: app/about/page.js -> /about
    const appMatch = rel.match(/^app\/(.+)\.(js|jsx|ts|tsx)$/);
    if (appMatch) {
      route = '/' + appMatch[1].replace(/\/page$/, '').replace(/\/index$/, '').replace(/\[.*?\]/g, ':param');
    }

    // src/pages/About.jsx -> /about
    const srcPagesMatch = rel.match(/^src\/pages\/(.+)\.(js|jsx|ts|tsx)$/);
    if (srcPagesMatch) {
      route = '/' + srcPagesMatch[1].replace(/\/index$/, '').replace(/\[.*?\]/g, ':param');
    }

    // src/views/Login.jsx -> /login
    const viewsMatch = rel.match(/^src\/views\/(.+)\.(js|jsx|ts|tsx)$/);
    if (viewsMatch) {
      route = '/' + viewsMatch[1].replace(/\/index$/, '').replace(/\[.*?\]/g, ':param');
    }

    // src/screens/Home.jsx -> /home
    const screensMatch = rel.match(/^src\/screens\/(.+)\.(js|jsx|ts|tsx)$/);
    if (screensMatch) {
      route = '/' + screensMatch[1].replace(/\/index$/, '').replace(/\[.*?\]/g, ':param');
    }

    if (route) {
      const name = route.split('/').pop().replace(/^:/, '') || 'home';
      const baseName = path.basename(file, path.extname(file));
      if (!SKIP_FILES.includes(baseName) && !SKIP_FILES.includes(name)) {
        routes.add(JSON.stringify({ route, name: name.charAt(0).toUpperCase() + name.slice(1), file: rel }));
      }
    }
  }

  // If no routes found, check for index.html
  if (routes.size === 0) {
    const htmlFiles = findFiles(projectDir, 'index.html');
    if (htmlFiles.length > 0) {
      routes.add(JSON.stringify({ route: '/', name: 'Home', file: path.relative(projectDir, htmlFiles[0]) }));
    }
  }

  return [...routes].map(r => JSON.parse(r));
}

function detectFramework(projectDir) {
  try {
    const pkg = JSON.parse(fs.readFileSync(path.join(projectDir, 'package.json'), 'utf-8'));
    const deps = { ...pkg.dependencies, ...pkg.devDependencies };
    if (deps.next) return { framework: 'Next.js', cmd: 'npx next dev', port: 3000, buildCmd: 'npx next build', outDir: '.next' };
    if (deps['react-scripts']) return { framework: 'React (CRA)', cmd: 'npx react-scripts start', port: 3000, buildCmd: 'npx react-scripts build', outDir: 'build' };
    if (deps.vite) return { framework: 'Vite', cmd: 'npx vite', port: 5173, buildCmd: 'npx vite build', outDir: 'dist' };
    if (deps['@angular/core']) return { framework: 'Angular', cmd: 'npx ng serve', port: 4200, buildCmd: 'npx ng build', outDir: 'dist' };
    if (deps.nuxt || deps.nuxt3) return { framework: 'Nuxt.js', cmd: 'npx nuxt dev', port: 3000, buildCmd: 'npx nuxt build', outDir: '.output' };
    if (deps.svelte || deps['@sveltejs/kit']) return { framework: 'Svelte', cmd: 'npx vite dev', port: 5173, buildCmd: 'npx vite build', outDir: 'dist' };
    if (deps.gatsby) return { framework: 'Gatsby', cmd: 'npx gatsby develop', port: 8000, buildCmd: 'npx gatsby build', outDir: 'public' };
    if (deps.vue || deps['@vue/cli-service']) return { framework: 'Vue.js', cmd: 'npx vue-cli-service serve', port: 8080, buildCmd: 'npx vue-cli-service build', outDir: 'dist' };
    if (deps.parcel) return { framework: 'Parcel', cmd: 'npx parcel index.html', port: 1234, buildCmd: 'npx parcel build', outDir: 'dist' };
    if (deps['@11ty/eleventy']) return { framework: 'Eleventy', cmd: 'npx eleventy --serve', port: 8080, buildCmd: 'npx eleventy', outDir: '_site' };
    if (deps.hugo || fs.existsSync(path.join(projectDir, 'config.toml'))) return { framework: 'Hugo', cmd: 'hugo server', port: 1313, buildCmd: 'hugo', outDir: 'public' };
    if (deps.express) return { framework: 'Express.js', cmd: 'node server.js', port: 3000 };
    return { framework: 'Unknown', cmd: '', port: 3000 };
  } catch {
    return { framework: 'Unknown', cmd: '', port: 3000, outDir: '' };
  }
}

function getStartCommand(framework, projectDir, options) {
  if (options.url) return null; // direct URL mode
  const { cmd, port } = framework;
  return { cmd, port };
}

async function startDevServer(framework, projectDir) {
  const { cmd, port } = framework;
  if (!cmd) return null;
  
  log(`Starting dev server: ${cmd}`, '🚀');
  
  // Check if port is in use
  try {
    execSync(`netstat -ano | findstr :${port}`, { stdio: 'ignore', timeout: 2000 });
    log(`Port ${port} already in use — assuming server is running`, '⚠');
    return `http://localhost:${port}`;
  } catch {}

  const parts = cmd.split(' ');
  const proc = spawn(parts[0], parts.slice(1), {
    cwd: projectDir,
    stdio: 'pipe',
    shell: true,
    env: { ...process.env, BROWSER: 'none', PORT: String(port) },
  });

  let url = `http://localhost:${port}`;
  
  // Wait for server to start
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      resolve(url); // resolve anyway after timeout
    }, 30000);

    proc.stdout.on('data', (data) => {
      const text = data.toString();
      if (text.includes('Local:') || text.includes('localhost') || text.includes('ready')) {
        clearTimeout(timeout);
        resolve(url);
      }
    });

    proc.on('error', (err) => {
      clearTimeout(timeout);
      reject(err);
    });

    proc.on('exit', (code) => {
      if (code !== 0) log(`Server exited with code ${code}`, '⚠');
    });
  });
}

async function captureScreenshots(page, routes, outputDir, baseUrl) {
  log(`Capturing screenshots for ${routes.length} routes across 4 viewports...`, '📸');
  const results = [];

  for (const rt of routes) {
    const url = baseUrl + rt.route;
    log(`  Rendering ${rt.route} (${rt.name})`, '📄');
    
    const views = {};
    for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
      try {
        await page.setViewportSize(vp);
        await page.goto(url, { waitUntil: 'networkidle', timeout: 30000 });
        await sleep(500); // let animations settle
        
        // Create output directory
        const routeDir = path.join(outputDir, 'screenshots', rt.name.toLowerCase().replace(/\s+/g, '-'));
        fs.mkdirSync(routeDir, { recursive: true });
        
        const filename = `${vpName}.png`;
        const filepath = path.join(routeDir, filename);
        await page.screenshot({ path: filepath, fullPage: true });
        
        views[vpName] = `screenshots/${rt.name.toLowerCase().replace(/\s+/g, '-')}/${filename}`;
        log(`    ${vpName} (${vp.width}x${vp.height}) ✓`, '✔');
      } catch (err) {
        log(`    ${vpName} FAILED: ${err.message}`, '✘');
        views[vpName] = null;
      }
    }
    
    results.push({ route: rt.route, name: rt.name, file: rt.file, views });
  }
  
  return results;
}

async function generateGIF(screenshots, outputDir) {
  log('Generating demo GIF (requires ffmpeg)...', '🎬');
  
  try {
    execSync('ffmpeg -version', { stdio: 'ignore' });
  } catch {
    log('ffmpeg not found — skipping GIF generation', '⚠');
    log('Install ffmpeg: https://ffmpeg.org/download.html', 'ℹ');
    return null;
  }

  // Collect all desktop screenshots in order
  const desktopShots = screenshots
    .map(s => s.views.desktop)
    .filter(Boolean)
    .map(f => path.join(outputDir, f));

  if (desktopShots.length < 2) {
    log('Need at least 2 screenshots for GIF', '⚠');
    return null;
  }

  // Create a temp directory for frames
  const frameDir = path.join(outputDir, '.gif_frames');
  fs.mkdirSync(frameDir, { recursive: true });

  // Copy screenshots to frame dir with sequential naming
  let frameIndex = 0;
  for (const shot of desktopShots) {
    // Each screenshot gets multiple frames for a pause effect
    for (let f = 0; f < 3; f++) {
      const dest = path.join(frameDir, `frame_${String(frameIndex).padStart(4, '0')}.png`);
      fs.copyFileSync(shot, dest);
      frameIndex++;
    }
  }

  const outputPath = path.join(outputDir, 'demo.gif');
  
  try {
    execSync(
      `ffmpeg -y -framerate 2 -i "${path.join(frameDir, 'frame_%04d.png')}" -vf "scale=1200:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse" "${outputPath}"`,
      { stdio: 'ignore', timeout: 60000 }
    );
    // Cleanup
    fs.rmSync(frameDir, { recursive: true, force: true });
    log(`GIF created: ${outputPath}`, '✅');
    return 'demo.gif';
  } catch (err) {
    log(`GIF generation failed: ${err.message}`, '✘');
    fs.rmSync(frameDir, { recursive: true, force: true });
    return null;
  }
}

function generateMarkdown(screenshots, gifPath, routes, projectName, outputDir) {
  log('Generating UI showcase markdown...', '📝');

  const sections = [];

  // Hero GIF
  if (gifPath) {
    sections.push(`## 🎬 Project Demo\n\n<p align="center">\n  <img src="${gifPath}" alt="${projectName} Demo" width="800" />\n</p>\n\n---\n`);
  }

  // Desktop Gallery
  sections.push(`## 🖥️ Desktop Gallery (1440×900)\n\n<div align="center">\n`);
  for (const s of screenshots) {
    if (s.views.desktop) {
      sections.push(`  <details>\n    <summary><b>${s.name}</b> <code>${s.route}</code></summary>\n    <br />\n    <img src="${s.views.desktop}" alt="${s.name}" width="100%" />\n  </details>\n`);
    }
  }
  sections.push(`</div>\n\n---\n`);

  // Mobile Gallery
  sections.push(`## 📱 Mobile Gallery (375×812)\n\n<div align="center">\n`);
  for (const s of screenshots) {
    if (s.views.mobile) {
      sections.push(`  <details>\n    <summary><b>${s.name}</b> <code>${s.route}</code></summary>\n    <br />\n    <img src="${s.views.mobile}" alt="${s.name} Mobile" width="280" />\n  </details>\n`);
    }
  }
  sections.push(`</div>\n\n---\n`);

  // Tablet Gallery
  sections.push(`## 💻 Tablet Gallery (768×1024)\n\n<div align="center">\n`);
  for (const s of screenshots) {
    if (s.views.tablet) {
      sections.push(`  <details>\n    <summary><b>${s.name}</b> <code>${s.route}</code></summary>\n    <br />\n    <img src="${s.views.tablet}" alt="${s.name} Tablet" width="500" />\n  </details>\n`);
    }
  }
  sections.push(`</div>\n\n---\n`);

  // Responsive Comparison
  sections.push(`## 📐 Responsive Comparison\n\n| Page | Desktop | Tablet | Mobile |\n|------|---------|--------|--------|\n`);
  for (const s of screenshots) {
    sections.push(`| **${s.name}** | ${s.views.desktop ? `[View](${s.views.desktop})` : '—'} | ${s.views.tablet ? `[View](${s.views.tablet})` : '—'} | ${s.views.mobile ? `[View](${s.views.mobile})` : '—'} |\n`);
  }
  sections.push(`\n---\n`);

  // Pages Overview
  sections.push(`## 🗺️ Pages Overview\n\n| # | Page | Route | Source File |\n|---|------|-------|------------|\n`);
  for (let i = 0; i < routes.length; i++) {
    sections.push(`| ${i+1} | **${routes[i].name}** | \`${routes[i].route}\` | \`${routes[i].file}\` |\n`);
  }
  sections.push(`\n---\n`);

  const markdown = sections.join('\n');
  
  // Save to file
  const mdPath = path.join(outputDir, 'UI_SHOWCASE.md');
  fs.writeFileSync(mdPath, markdown, 'utf-8');
  log(`UI showcase saved: ${mdPath}`, '✅');

  // Also save screenshots JSON
  const jsonPath = path.join(outputDir, 'screenshots.json');
  fs.writeFileSync(jsonPath, JSON.stringify({ routes, screenshots, gifPath, generatedAt: new Date().toISOString() }, null, 2), 'utf-8');
  log(`Screenshots data saved: ${jsonPath}`, '✅');

  return markdown;
}

// ─── Main ───
async function main() {
  console.log('');
  console.log('╔════════════════════════════════════════════════════╗');
  console.log('║        UI DOCS AGENT — Automated Screenshot Tool  ║');
  console.log('╚════════════════════════════════════════════════════╝');
  console.log('');

  const args = process.argv.slice(2);
  if (args.includes('--help') || args.length === 0) {
    console.log('Usage: node ui_docs_agent.js /path/to/project [options]');
    console.log('');
    console.log('Options:');
    console.log('  --port <num>       Dev server port (default: auto-detect)');
    console.log('  --output <dir>     Output directory (default: ./ui-docs)');
    console.log('  --url <url>        Direct URL instead of starting dev server');
    console.log('  --build            Run build before capturing (npm run build)');
    console.log('  --gif              Generate demo GIF (requires ffmpeg)');
    console.log('  --help             Show this help');
    console.log('');
    console.log('Prerequisites:');
    console.log('  npm install playwright');
    console.log('  npx playwright install chromium');
    console.log('  (optional) ffmpeg for GIF generation');
    console.log('');
    return;
  }

  const projectDir = path.resolve(args[0]);
  if (!fs.existsSync(projectDir)) {
    console.error(`Project directory not found: ${projectDir}`);
    process.exit(1);
  }

  const options = {
    port: parseInt(args.find(a => a.startsWith('--port='))?.split('=')[1] || args[args.indexOf('--port') + 1]) || null,
    output: path.resolve(args.find(a => a.startsWith('--output='))?.split('=')[1] || args[args.indexOf('--output') + 1] || path.join(projectDir, 'ui-docs')),
    url: args.find(a => a.startsWith('--url='))?.split('=')[1] || args[args.indexOf('--url') + 1] || null,
    build: args.includes('--build'),
    gif: args.includes('--gif'),
  };

  fs.mkdirSync(options.output, { recursive: true });

  log(`Project: ${projectDir}`, '📁');
  log(`Output:  ${options.output}`, '📁');

  // Detect framework
  const framework = detectFramework(projectDir);
  log(`Framework: ${framework.framework}`, '🔧');

  // Detect routes
  const routes = detectRoutes(projectDir);
  if (routes.length === 0) {
    log('No routes detected — using root path /', '⚠');
    routes.push({ route: '/', name: 'Home', file: 'index.html' });
  }
  log(`Routes found: ${routes.length}`, '🗺️');
  for (const rt of routes) {
    log(`  ${rt.route} (${rt.name})`, '📄');
  }

  // Determine base URL
  let baseUrl = options.url;
  let serverProc = null;

  if (!baseUrl) {
    const port = options.port || framework.port || 3000;
    baseUrl = `http://localhost:${port}`;
    
    if (options.build) {
      log('Running build...', '🏗️');
      try {
        execSync(framework.buildCmd || 'npm run build', { cwd: projectDir, stdio: 'inherit', timeout: 120000 });
        log('Build complete', '✅');
      } catch (err) {
        log(`Build failed: ${err.message}`, '✘');
      }
    }

    // Start dev server if needed
    if (framework.cmd) {
      log('Starting dev server...', '🚀');
      baseUrl = await startDevServer(framework, projectDir);
      if (!baseUrl) {
        log('Could not start dev server — trying localhost:3000', '⚠');
        baseUrl = `http://localhost:3000`;
      }
    }
  }

  log(`Base URL: ${baseUrl}`, '🌐');

  // Playwright capture
  let browser;
  try {
    const { chromium } = require('playwright');
    browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({ deviceScaleFactor: 2 });
    const page = await context.newPage();

    // Verify server is reachable
    try {
      await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 15000 });
      log('Server reachable ✓', '✅');
    } catch {
      log('Cannot reach server — screenshot capture will likely fail', '⚠');
    }

    const screenshotResults = await captureScreenshots(page, routes, options.output, baseUrl);

    await browser.close();

    // Generate GIF
    let gifPath = null;
    if (options.gif) {
      gifPath = await generateGIF(screenshotResults, options.output);
    }

    // Generate markdown
    const pName = path.basename(projectDir);
    const markdown = generateMarkdown(screenshotResults, gifPath, routes, pName, options.output);

    log('');
    log('╔════════════════════════════════════════════════════╗');
    log('║           UI DOCS GENERATION COMPLETE!            ║');
    log('╚════════════════════════════════════════════════════╝');
    log('');
    log(`Screenshots: ${options.output}/screenshots/`, '📸');
    log(`Showcase:    ${options.output}/UI_SHOWCASE.md`, '📝');
    if (gifPath) log(`Demo GIF:    ${path.join(options.output, gifPath)}`, '🎬');
    log('');
    log('Add the UI_SHOWCASE.md content to your README.md', '💡');
    log('');

  } catch (err) {
    log(`Fatal error: ${err.message}`, '💥');
    console.error(err);
    if (browser) await browser.close().catch(() => {});
    process.exit(1);
  }
}

main();
