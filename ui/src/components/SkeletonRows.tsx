// 在列表加载时显示带流光动画的占位行。
export function SkeletonRows({ rows = 3 }: { rows?: number }) {
  return (
    <div className="skeleton-rows" role="status" aria-label="正在读取收件箱">
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="skeleton-row">
          <span className="skeleton-dot" />
          <span className="skeleton-line wide" />
          <span className="skeleton-line narrow" />
        </div>
      ))}
    </div>
  );
}
