/**
 * 收件箱勾选模型的纯函数（FE-01）。
 *
 * 交互口径：单条与批量都先勾选、再确认归类；「全选本页」只作用于当前页，
 * 选中数量只按当前页计算，因此翻页后残留的旧 id 不会让数量虚高。
 * 这些逻辑放在纯函数里，便于用 node:test 直接验证分页边界。
 */

/** 从商户名里猜一个关键词，减少输入（如「未识别商户 8821」→ 8821） */
export function guessKeyword(merchant: string): string {
  const digits = merchant.match(/\d{3,}/);
  if (digits) return digits[0];
  return merchant.replace(/[（）()·\s]/g, "").slice(0, 12);
}

/** 勾选 / 取消勾选一条记录（保持勾选顺序稳定） */
export function toggleSelection(selected: string[], id: string): string[] {
  return selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id];
}

/** 只保留当前页的选中项：翻页后旧页码的 id 不计入数量、不参与归类 */
export function pageSelection(selected: string[], pageIds: string[]): string[] {
  const onPage = new Set(pageIds);
  return selected.filter((id) => onPage.has(id));
}

/** 本页是否已全选（当前页有数据且全部勾选） */
export function isPageFullySelected(selected: string[], pageIds: string[]): boolean {
  if (pageIds.length === 0) return false;
  return pageSelection(selected, pageIds).length === pageIds.length;
}

/**
 * 「全选本页」/「取消全选本页」：把选中集合收敛为当前页的 id 集合。
 * 全选时结果严格等于 pageIds（不会带上其他页的残留），取消时只摘掉当前页。
 */
export function togglePageSelection(selected: string[], pageIds: string[]): string[] {
  if (isPageFullySelected(selected, pageIds)) {
    const onPage = new Set(pageIds);
    return selected.filter((id) => !onPage.has(id));
  }
  return [...pageIds];
}

/** 当前页选中项的金额合计（整数分），用于批量操作前的总览 */
export function sumSelectedAmount(items: Array<{ id: string; amount: number }>, selected: string[]): number {
  const onPage = new Set(selected);
  return items.reduce((sum, item) => (onPage.has(item.id) ? sum + item.amount : sum), 0);
}