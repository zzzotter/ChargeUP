#!/usr/bin/env node
/**
 * 零依赖的「契约守卫」静态检查（`pnpm lint`）。
 *
 * 作用：把已经修复的契约缺陷固化成规则，防止回归。相比通用 ESLint，
 * 它只检查与 §7 冻结契约强相关的几条硬约束，不需要额外安装依赖。
 *
 * 规则：
 *  1. 禁止硬编码演示日期（CURRENT_MONTH / DEMO_TODAY）—— F-07
 *  2. 禁止 `details?.[0]` 取字段错误，必须用 ApiError.fieldErrors —— F-04
 *  3. 禁止只接受 .csv 的扩展名校验（微信导出是 .xlsx）—— F-05
 *  4. 禁止两阶段导入残留（commitCsvImport / imports/csv/commit）—— F-01
 *  5. 禁止 spinner 动画（设计基线要求 skeleton shimmer）—— AC-F-03
 *  6. 禁止硬编码十六进制色值（只允许 globals.css 的令牌）—— §2
 *  7. 禁止 emoji 充当图标（统一 lucide-react）—— §2
 *  8. 禁止界面出现开发痕迹（接口路径 / 源码文件名 / 环境变量名）—— FE-04
 *  9. 禁止界面出现技术术语（整数分 / 幂等 / GBK / 干跑 / 口径）—— FE-04
 *
 * 用法：node scripts/lint.mjs [--quiet]
 * 退出码：0 通过；1 发现违规。
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const SCAN_DIRS = ["app", "components", "lib"];
const EXTENSIONS = new Set([".ts", ".tsx"]);
const SKIP_DIRS = new Set(["node_modules", ".next", "dist", "coverage"]);

const RULES = [
  {
    id: "no-demo-clock",
    message: "禁止硬编码演示日期：请用 @/lib/clock 的 todayISO() / currentMonth()（F-07）",
    test: (line) => /\b(DEMO_TODAY|CURRENT_MONTH)\b/.test(line),
  },
  {
    id: "no-details-index",
    message: "禁止用 details?.[0] 取字段错误：请用 ApiError.fieldErrors（F-04）",
    test: (line) => /\.details\s*\?\.\s*\[0\]/.test(line),
  },
  {
    id: "no-csv-only",
    message: "禁止只接受 .csv：微信账单导出为 .xlsx（F-05）",
    test: (line) => /\\\.csv\$/i.test(line),
  },
  {
    id: "no-two-phase-import",
    message: "禁止两阶段导入残留：/imports/csv 上传即入库，无 commit 端点（F-01）",
    test: (line) => /(commitCsvImport|csv\/commit)/.test(line),
  },
  {
    id: "no-spinner",
    message: "禁止 spinner 动画：加载态统一用 skeleton shimmer（AC-F-03）",
    test: (line) => /animate-spin/.test(line),
  },
  {
    id: "no-hex-color",
    message: "禁止硬编码色值：颜色只能引用 globals.css 的令牌（§2）",
    test: (line) => /#[0-9a-fA-F]{3,8}\b/.test(line),
  },
  {
    id: "no-emoji-icon",
    message: "禁止用 emoji 充当图标：请使用 lucide-react（§2）",
    test: (line) => /\p{Extended_Pictographic}/u.test(line),
  },
  {
    id: "no-dev-traces-in-ui",
    message:
      "面向用户的界面不得出现开发痕迹（接口路径 / 源码文件名 / 环境变量名 / DevNote），改写成人话（FE-04）",
    test: (line) =>
      /(NEXT_PUBLIC_|\/api\/dev\b|\bDevNote\b|lib\/api\/client\.ts|\bclient\.ts\b|\btypes\.ts\b)/.test(line),
    // 只检查用户可见界面；开发桩路由（app/api/dev/*）本身就是内部代码，不在此列
    scope: /^(app|components)\//,
    exclude: /^app\/api\//,
  },
  {
    id: "no-jargon-copy",
    message:
      "面向用户的文案不要用技术术语（整数分 / 幂等 / GBK / 干跑 / 口径），改成用户听得懂的说法（FE-04）",
    test: (line) => /(整数「?分」?|幂等|GBK|干跑|口径)/.test(line),
    scope: /^(app|components)\//,
    exclude: /^app\/api\//,
  },
];

function* walk(dir) {
  let entries;
  try {
    entries = readdirSync(dir, { withFileTypes: true });
  } catch {
    return;
  }
  for (const entry of entries) {
    if (SKIP_DIRS.has(entry.name)) continue;
    if (entry.name.startsWith(".")) continue;
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      yield* walk(full);
    } else if (EXTENSIONS.has(entry.name.slice(entry.name.lastIndexOf(".")))) {
      yield full;
    }
  }
}

/** 注释行不参与契约检查（说明性文字里出现旧常量名是正常的） */
function isCommentLine(line) {
  const trimmed = line.trim();
  return (
    trimmed.startsWith("//") ||
    trimmed.startsWith("/*") ||
    trimmed.startsWith("*") ||
    trimmed.startsWith("{/*")
  );
}

const violations = [];
let scanned = 0;

for (const dir of SCAN_DIRS) {
  for (const file of walk(join(ROOT, dir))) {
    scanned += 1;
    const relativePath = relative(ROOT, file).replace(/\\/g, "/");
    const source = readFileSync(file, "utf8");
    const lines = source.split(/\r?\n/);
    lines.forEach((line, index) => {
      if (isCommentLine(line)) return;
      for (const rule of RULES) {
        if (rule.scope && !rule.scope.test(relativePath)) continue;
        if (rule.exclude && rule.exclude.test(relativePath)) continue;
        if (rule.test(line)) {
          violations.push({
            file: relativePath,
            line: index + 1,
            rule: rule.id,
            message: rule.message,
            text: line.trim(),
          });
        }
      }
    });
  }
}

if (violations.length > 0) {
  console.error(`✖ 契约守卫发现 ${violations.length} 处违规（已扫描 ${scanned} 个文件）：\n`);
  for (const item of violations) {
    console.error(`  ${item.file}:${item.line}  [${item.rule}]`);
    console.error(`    ${item.message}`);
    console.error(`    > ${item.text}\n`);
  }
  process.exit(1);
}

console.log(`✔ 契约守卫通过（${scanned} 个文件，${RULES.length} 条规则）`);
