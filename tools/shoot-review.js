// Скриншоты для визуальной проверки новой навигации.
const { chromium } = require("C:/Users/aimc-user/AppData/Local/Temp/pw/node_modules/playwright-core");
const path = require("path");
const fs = require("fs");

const BASE = "http://127.0.0.1:8000/isWiki";
const OUT = "C:/Users/aimc-user/AppData/Local/Temp/shots";
fs.mkdirSync(OUT, { recursive: true });

const targets = [
  ["home", ""],
  ["timeline", "временная-лента/"],
  ["paleolith", "палеолит/огонь/"],
  ["drevo", "технологии/древо/"],
  ["map", "технологии/карта-зависимостей/"],
  ["problems", "проблемы/критические-узкие-места/"],
  ["energy", "энергия/водяное-колесо/"],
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

  for (const [name, slug] of targets) {
    const url = `${BASE}/${slug}`;
    const resp = await page.goto(url, { waitUntil: "load", timeout: 30000 });
    console.log(`${name}: HTTP ${resp.status()}  ${url}`);
    await page.waitForTimeout(1000);
    await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: false });
    if (name === "home") {
      await page.screenshot({ path: path.join(OUT, `${name}-full.png`), fullPage: true });
    }
  }

  // мобильный вид главной
  const mobile = await browser.newPage({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    deviceScaleFactor: 1,
  });
  await mobile.goto(`${BASE}/`, { waitUntil: "load", timeout: 30000 });
  await mobile.waitForTimeout(1000);
  await mobile.screenshot({ path: path.join(OUT, "home-mobile.png"), fullPage: false });
  console.log("home-mobile: ok");

  // диагностика
  const diag = await page.evaluate(() => ({
    title: document.title,
    h1: document.querySelector("h1")?.innerText,
    cards: document.querySelectorAll(".card").length,
    navLinks: document.querySelectorAll(".md-nav--primary a").length,
    tables: document.querySelectorAll("table").length,
    badges: document.querySelectorAll(".badge").length,
    horizontalScroll: document.documentElement.scrollWidth > window.innerWidth + 2,
  }));
  console.log(JSON.stringify(diag, null, 2));

  await browser.close();
})().catch((e) => {
  console.error("ОШИБКА:", e.message);
  process.exit(1);
});