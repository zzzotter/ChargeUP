import { ButtonLink, EmptyArt } from "@/components/ui";

export default function NotFound() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-2 text-center">
      <EmptyArt />
      <p className="text-sm font-semibold">页面不存在</p>
      <p className="max-w-[24rem] text-[10px] leading-relaxed text-ink-4">
        地址可能写错了，或者这个页面暂时还没有内容。侧栏与底部标签里的入口都可以正常使用。
      </p>
      <ButtonLink href="/" variant="ghost" className="mt-2">
        返回仪表盘
      </ButtonLink>
    </div>
  );
}
