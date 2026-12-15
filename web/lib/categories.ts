"use client";

/**
 * 分类目录缓存：后端 categoryId 是数字字符串，名称/配色必须以接口为准。
 * 一次请求、模块级缓存，供列表、图表、表单共用。
 */
import { useMemo, useEffect, useState } from "react";

import { listCategories } from "@/lib/api/client";
import type { CategoryType, CategoryWithCount } from "@/lib/api/types";
import { selectableCategories } from "@/lib/category-select";

let cache: Promise<CategoryWithCount[]> | null = null;

export function loadCategories(): Promise<CategoryWithCount[]> {
  if (!cache) {
    cache = listCategories().catch((error) => {
      cache = null;
      throw error;
    });
  }
  return cache;
}

/** 让分类变更（新建/改名/停用/删除）后立刻生效 */
export function invalidateCategories() {
  cache = null;
}

export function useCategories(): CategoryWithCount[] {
  const [categories, setCategories] = useState<CategoryWithCount[]>([]);

  useEffect(() => {
    let alive = true;
    loadCategories()
      .then((items) => {
        if (alive) setCategories(items);
      })
      .catch(() => {
        /* 分类加载失败时退化为「未分类」，不阻塞主内容 */
      });
    return () => {
      alive = false;
    };
  }, []);

  return categories;
}

/**
 * 归类类选择器用的分类：默认只列启用项（FE-02）。
 * 展示历史记录名称请继续用 `useCategories()` + `nameOf()`，停用分类的名称不能消失。
 */
export function useActiveCategories(type?: CategoryType): CategoryWithCount[] {
  const categories = useCategories();
  return useMemo(() => selectableCategories(categories, { type }), [categories, type]);
}

export function nameOf(categories: CategoryWithCount[], categoryId: string | null): string | null {
  if (!categoryId) return null;
  return categories.find((item) => item.id === categoryId)?.name ?? null;
}

export function toneOf(categories: CategoryWithCount[], categoryId: string | null): string | null {
  if (!categoryId) return null;
  return categories.find((item) => item.id === categoryId)?.tone ?? null;
}