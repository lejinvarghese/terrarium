import { test, expect } from "@playwright/test";
import fs from "fs";
import path from "path";

test.describe("Performance Profiling", () => {
  test("analyze main page rendering and JS execution", async ({
    page,
    browser,
  }) => {
    // We use CDP session to get detailed performance metrics
    const client = await page.context().newCDPSession(page);
    await client.send("Performance.enable");

    // Start tracing to capture main thread blocking
    const tracePath = path.join(process.cwd(), "performance-trace.json");
    await browser.startTracing(page, {
      path: tracePath,
      screenshots: true,
      categories: [
        "-*",
        "devtools.timeline",
        "v8.execute",
        "disabled-by-default-devtools.timeline",
        "disabled-by-default-devtools.timeline.frame",
      ],
    });

    // Go to the main page with Preloader disabled via session storage
    await page.addInitScript(() => {
      window.sessionStorage.setItem("terrarium_preloader_shown", "true");
    });

    await page.goto("http://localhost:3003/", { waitUntil: "networkidle" });

    // Let any 3D/animations run for a few seconds
    await page.waitForTimeout(3000);

    // Stop tracing
    await browser.stopTracing();

    // Gather metrics
    const metrics = await client.send("Performance.getMetrics");
    const metricMap = metrics.metrics.reduce(
      (acc, curr) => {
        acc[curr.name] = curr.value;
        return acc;
      },
      {} as Record<string, number>,
    );

    console.log("--- Performance Metrics ---");
    console.log(
      `JS Heap Used: ${(metricMap["JSHeapUsedSize"] / 1024 / 1024).toFixed(2)} MB`,
    );
    console.log(`Layout Count: ${metricMap["LayoutCount"]}`);
    console.log(`Recalc Style Count: ${metricMap["RecalcStyleCount"]}`);
    console.log(`TaskDuration: ${metricMap["TaskDuration"]}s`);

    // Evaluate Web Vitals using the standard web-vitals patterns or window.performance
    const paintMetrics = await page.evaluate(() => {
      const paintStats = performance.getEntriesByType("paint");
      return paintStats.map((p) => ({ name: p.name, startTime: p.startTime }));
    });

    console.log("--- Paint Metrics ---", paintMetrics);

    expect(metricMap["TaskDuration"]).toBeLessThan(5); // Adjust threshold as needed

    // Save summary
    fs.writeFileSync(
      path.join(process.cwd(), "performance-summary.json"),
      JSON.stringify(
        {
          metrics: metricMap,
          paintMetrics,
        },
        null,
        2,
      ),
    );
  });
});
