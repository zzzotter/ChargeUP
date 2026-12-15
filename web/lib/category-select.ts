/**
 * 分类选择器口径（FE-02 / 缺陷 1）。
 *
 * 停用分类属于「不再参与新建归类」，而不是删除：
 * - 归类类选择器（快捷填写、收件箱、交易详情、规则目标、衣橱）默认只列启用项；
 * - 历史交易仍按**全量**目录显示原分类名（`nameOf` 走全量目录，不经过这里）；
 * - 账本筛选需要能筛出停用分类下的历史记录，可显式 `includeInactive`；
 * - 交易详情里「当前值恰好是停用分类」时必须保留该选项，否则下拉框会显示成别的值。
 */

type SelectableCategory = {
  id: string;
  type: string;
  /** 缺字段按「启用」处理，兼容尚未返回该字段的旧响应 */
  isActive?: boolean;
};

export function isCategoryActive(category: { isActive?: boolean }): boolean {
  return category.isActive !== false;
}

export function selectableCategories<T extends SelectableCategory>(
  categories: T[],
  options: {
    /** 只取某一收支方向的分类 */
    type?: string;
    /** 连停用分类一起列（账本筛选这类「看历史」的选择器用） */
    includeInactive?: boolean;
    /** 无论是否停用都要保留的 id（交易详情当前值） */
    keepIds?: Array<string | null | undefined>;
  } = {},
): T[] {
  const { type, includeInactive = false, keepIds = [] } = options;
  const keep = new Set(keepIds.filter((id): id is string => typeof id === "string" && id.length > 0));

  return categories.filter((category) => {
    if (type && category.type !== type) return false;
    if (includeInactive) return true;
    return isCategoryActive(category) || keep.has(category.id);
  });
}