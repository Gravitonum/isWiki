// Скриншоты вики через playwright-core + уже скачанный chromium.
// Запуск: node /tmp/pw/shoot.js
const { chromium } = require("C:/Users/aimc-user/AppData/Local/Temp/pw/node_modules/playwright-core");
const path = require("path");

const BASE = "http://127.0.0.1:8000/isWiki";
const OUT = "C:/Users/aimc-user/AppData/Local/Temp/shots";

const targets = [
  ["home", `${BASE}/`],
  ["zhelezo", `${BASE}/технологии/металлы/железо-и-сталь/`],
  ["drevo", `${BASE}/технологии/древо/`],
];

(async () => {
  const browser = await chromium.launch({
    executablePath: path.join(
      process.env.LOCALAPPDATA,
      "ms-playwright/chromium-1200/chrome-win64/chrome.exe"
    ),
    args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
  });

  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });

  for (const [name, url] of targets) {
    const resp = await page.goto(url, { waitUntil: "load", timeout: 30000 });
    console.log(`${name}: HTTP ${resp.status()}`);
    await page.waitForTimeout(1200);
    await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: false });
    await page.screenshot({ path: path.join(OUT, `${name}-full.png`), fullPage: true });
  }

  // Заодно соберём диагностику вёрстки
  await page.goto(`${BASE}/`, { waitUntil: "load" }); await page.waitForTimeout(1200);
  const diag = await page.evaluate(() => ({
    title: document.title,
    h1: document.querySelector("h1")?.innerText,
    cards: document.querySelectorAll(".card").length,
    navLinks: document.querySelectorAll(".md-nav--primary a").length,
    tables: document.querySelectorAll("table").length,
    badges: document.querySelectorAll(".badge").length,
    bodyWidth: document.body.scrollWidth,
    viewportWidth: window.innerWidth,
    horizontalScroll: document.body.scrollWidth > window.innerWidth + 2,
  }));
  console.log("\nДИАГНОСТИКА ГЛАВНОЙ:", JSON.stringify(diag, null, 2));

  await browser.close();
})().catch((e) => {
  console.error("ОШИБКА:", e.message);
  process.exit(1);
});