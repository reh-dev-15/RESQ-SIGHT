import express from "express";
import helmet from "helmet";
import { execFile } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { promisify } from "node:util";
import { createServer as createViteServer } from "vite";
import dotenv from "dotenv";

dotenv.config();

const execFileAsync = promisify(execFile);
const PORT = 3000;
const ROOT_DIR = process.cwd();
const EDGE_ID_RE = /^[A-Za-z0-9_-]{1,16}$/;

// In-memory token bucket rate limiter (30 req/min per IP for uploads)
const uploadBuckets = new Map<string, { tokens: number; lastMs: number }>();

function checkUploadRateLimit(ip: string): boolean {
  const now = Date.now();
  const capacity = 30;
  const bucket = uploadBuckets.get(ip) ?? { tokens: capacity, lastMs: now };
  const elapsedSec = Math.max(0, (now - bucket.lastMs) / 1000);
  const nextTokens = Math.min(capacity, bucket.tokens + elapsedSec * (capacity / 60));
  if (nextTokens < 1) {
    uploadBuckets.set(ip, { tokens: nextTokens, lastMs: now });
    return false;
  }
  uploadBuckets.set(ip, { tokens: nextTokens - 1, lastMs: now });
  return true;
}

async function runPythonMission(params: {
  edgeMode: boolean;
  teams?: number;
  blocked: string[];
}) {
  const args = ["run_demo.py", "--json"];
  if (params.edgeMode) {
    args.push("--edge");
  }
  if (typeof params.teams === "number" && Number.isInteger(params.teams)) {
    args.push("--teams", String(params.teams));
  }
  if (params.blocked.length > 0) {
    args.push("--blocked", params.blocked.join(","));
  }

  const { stdout } = await execFileAsync("python3", args, {
    cwd: ROOT_DIR,
    timeout: 15000,
    maxBuffer: 10 * 1024 * 1024,
  });
  return JSON.parse(stdout);
}

async function startServer() {
  const app = express();
  app.use(
    helmet({
      // Allow AI Studio preview iframe & Google Maps tiles/fonts without blocking embeds
      xFrameOptions: false,
      crossOriginEmbedderPolicy: false,
      crossOriginOpenerPolicy: false,
      contentSecurityPolicy: {
        directives: {
          defaultSrc: ["'self'"],
          scriptSrc: [
            "'self'",
            "'unsafe-inline'",
            "'unsafe-eval'",
            "https://maps.googleapis.com",
            "https://maps.gstatic.com",
          ],
          styleSrc: [
            "'self'",
            "'unsafe-inline'",
            "https://fonts.googleapis.com",
          ],
          fontSrc: ["'self'", "data:", "https://fonts.gstatic.com"],
          imgSrc: [
            "'self'",
            "data:",
            "blob:",
            "https://basemaps.cartocdn.com",
            "https://*.basemaps.cartocdn.com",
            "https://server.arcgisonline.com",
            "https://*.googleapis.com",
            "https://*.gstatic.com",
          ],
          connectSrc: [
            "'self'",
            "blob:",
            "data:",
            "https://basemaps.cartocdn.com",
            "https://*.basemaps.cartocdn.com",
            "https://server.arcgisonline.com",
            "https://maps.googleapis.com",
            "https://maps.gstatic.com",
            "https://*.googleapis.com",
          ],
          mediaSrc: ["'self'", "blob:"],
          workerSrc: ["'self'", "blob:"],
          childSrc: ["'self'", "blob:"],
          objectSrc: ["'none'"],
          frameAncestors: ["*"],
          upgradeInsecureRequests: null,
        },
      },
    })
  );
  app.use(express.json({ limit: "1mb" }));

  // Restricted CORS for local preview origins
  app.use((req, res, next) => {
    const origin = req.headers.origin;
    if (
      origin &&
      (origin.startsWith("http://localhost:") ||
        origin.startsWith("http://127.0.0.1:") ||
        origin.includes(".run.app"))
    ) {
      res.setHeader("Access-Control-Allow-Origin", origin);
      res.setHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
      res.setHeader("Access-Control-Allow-Headers", "Content-Type");
    }
    if (req.method === "OPTIONS") {
      res.status(204).end();
      return;
    }
    next();
  });

  app.get("/api/health", (_req, res) => {
    res.json({ status: "ok", app: "ResQ-Sight" });
  });

  app.get("/api/mission", async (req, res) => {
    try {
      const edgeMode = req.query.edge === "true" || req.query.edge === "1";
      let teams: number | undefined;
      if (typeof req.query.teams === "string" && req.query.teams.trim() !== "") {
        const parsed = Number.parseInt(req.query.teams, 10);
        if (!Number.isInteger(parsed) || parsed < 0 || parsed > 20) {
          res.status(400).json({ error: "teams must be an integer between 0 and 20" });
          return;
        }
        teams = parsed;
      }

      const blocked: string[] = [];
      if (typeof req.query.blocked === "string" && req.query.blocked.trim() !== "") {
        for (const raw of req.query.blocked.split(",")) {
          const tok = raw.trim();
          if (!EDGE_ID_RE.test(tok)) {
            res.status(400).json({ error: `Invalid road edge ID: ${tok}` });
            return;
          }
          blocked.push(tok);
        }
      }

      const payload = await runPythonMission({ edgeMode, teams, blocked });
      res.json(payload);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Failed to run mission pipeline";
      res.status(500).json({ error: message });
    }
  });

  app.post("/api/upload-validate", (req, res) => {
    const ip = req.ip || "127.0.0.1";
    if (!checkUploadRateLimit(ip)) {
      res.status(429).json({ error: "Rate limit exceeded (30 requests/min)" });
      return;
    }
    const { filename, sizeBytes } = req.body ?? {};
    if (typeof filename !== "string" || typeof sizeBytes !== "number") {
      res.status(400).json({ error: "filename and sizeBytes are required" });
      return;
    }
    const baseName = path.basename(filename);
    const ext = path.extname(baseName).toLowerCase();
    const allowed = new Set([".jpg", ".jpeg", ".png", ".mp4", ".json", ".geojson"]);
    if (!baseName || baseName !== filename || !allowed.has(ext)) {
      res.status(400).json({ error: "Invalid filename or unsupported extension" });
      return;
    }
    if (sizeBytes <= 0 || sizeBytes > 50 * 1024 * 1024) {
      res.status(400).json({ error: "File size must be between 1 byte and 50 MB" });
      return;
    }
    res.json({ status: "validated", filename: baseName, ext, sizeBytes });
  });

  app.get("/api/exports/:filename", (req, res) => {
    const rawName = req.params.filename;
    const safeName = path.basename(rawName);
    const allowed = new Set([
      "detections.geojson",
      "detections.csv",
      "georef_accuracy_report.csv",
      "annotated_uav_demo.mp4",
    ]);
    if (safeName !== rawName || !allowed.has(safeName)) {
      res.status(400).json({ error: "Invalid export artifact requested" });
      return;
    }
    const outputsDir = path.resolve(ROOT_DIR, "data", "outputs");
    const targetPath = path.resolve(outputsDir, safeName);
    if (!targetPath.startsWith(outputsDir + path.sep) || !fs.existsSync(targetPath)) {
      res.status(404).json({ error: "Export file not yet generated" });
      return;
    }
    if (req.query.inline === "1" || (safeName.endsWith(".mp4") && req.query.download !== "1")) {
      res.sendFile(targetPath);
      return;
    }
    res.download(targetPath, safeName);
  });

  if (process.env.NODE_ENV !== "production") {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(ROOT_DIR, "dist");
    app.use(express.static(distDir));
    app.get("*", (_req, res) => {
      res.sendFile(path.join(distDir, "index.html"));
    });
  }

  app.listen(PORT, "0.0.0.0", () => {
    console.log(`ResQ-Sight server listening on http://localhost:${PORT}`);
  });
}

startServer();
