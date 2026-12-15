/**
 * 静态资源地址解析（FE-08）。
 *
 * 后端保存图片后返回的是站内路径（`/uploads/wardrobe/2026/12/xxx.png`）：
 * - 同源部署（反向代理把 `/uploads` 也转给后端）时原样使用；
 * - 直连后端开发时（`NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000/api/v1`）要补上后端源，
 *   否则浏览器会去前端端口找 `/uploads`，图片全部 404。
 *
 * `base` 传当前 API 基址：空字符串表示同源（开发桩或同源代理）。
 */
export function resolveAssetPath(
  path: string | null | undefined,
  base: string,
): string | null {
  if (!path) return null;
  // 已经是绝对地址 / 内联数据 / 本地预览时不动
  if (/^(https?:)?\/\//i.test(path) || path.startsWith("data:") || path.startsWith("blob:")) {
    return path;
  }
  if (!path.startsWith("/")) return path;

  const trimmed = base.trim();
  if (!trimmed) return path;

  try {
    return `${new URL(trimmed).origin}${path}`;
  } catch {
    // 相对基址（同源代理）解析失败时，说明本来就同源
    return path;
  }
}