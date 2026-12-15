import type { SVGProps } from 'react';

export type NavIconProps = SVGProps<SVGSVGElement> & {
  size?: number;
};

function createIconProps(size: number, props: SVGProps<SVGSVGElement>) {
  return {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.65,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
    ...props,
  };
}

/** 全量图谱 / Knowledge Explorer：多节点互联星座拓扑网络 */
export function ExploreGraphIcon({ size = 21, ...props }: NavIconProps) {
  return (
    <svg {...createIconProps(size, props)}>
      <path
        d="M6.6 8.5 L13.7 5.9 M16.3 7.1 L18.1 12.6 M10.2 18.1 L16.9 15.4"
        strokeWidth={1.15}
        strokeOpacity={0.44}
      />
      <path
        d="M12.8 9.2 L14.4 6.8 M8.6 10.5 L6.6 9.8 M13.7 12.4 L16.9 13.8 M10.2 13.9 L9.1 17.0"
        strokeWidth={1.45}
        strokeOpacity={0.82}
      />
      <circle cx="11.2" cy="11.4" r="2.7" fill="currentColor" fillOpacity={0.24} />
      <circle cx="15.6" cy="5.2" r="2" fill="currentColor" fillOpacity={0.14} />
      <circle cx="4.8" cy="9.2" r="1.85" fill="currentColor" fillOpacity={0.14} />
      <circle cx="18.8" cy="14.6" r="2.05" fill="currentColor" fillOpacity={0.14} />
      <circle cx="8.4" cy="18.8" r="1.95" fill="currentColor" fillOpacity={0.14} />
    </svg>
  );
}

/** 推理 / Reasoning：神经逻辑大脑 + 洞察推理星芒 */
export function ReasoningIcon({ size = 21, ...props }: NavIconProps) {
  return (
    <svg {...createIconProps(size, props)}>
      <path
        d="M11.6 5.6 C9.3 4.6 6.5 5.6 6.0 8.1 C4.3 8.8 3.6 10.8 4.4 12.7 C3.9 14.7 5.2 16.9 7.3 17.4 C7.8 19.2 10.0 19.9 11.6 18.9 Z"
        fill="currentColor"
        fillOpacity={0.16}
        stroke="none"
      />
      <path d="M11.6 5.6 C9.3 4.6 6.5 5.6 6.0 8.1 C4.3 8.8 3.6 10.8 4.4 12.7 C3.9 14.7 5.2 16.9 7.3 17.4 C7.8 19.2 10.0 19.9 11.6 18.9 V5.6" />
      <path d="M11.6 18.9 C13.2 19.9 15.5 19.2 16.0 17.3 C18.1 16.7 19.2 14.6 18.6 12.5" />
      <path
        d="M8.1 9.6 C8.2 11.0 9.4 11.7 11.6 11.7 M7.3 14.5 C8.7 14.5 9.6 13.8 10.2 13.0 M11.6 14.6 C13.3 14.6 14.5 13.9 15.2 12.9"
        strokeWidth={1.35}
        strokeOpacity={0.72}
      />
      <path
        d="M17.1 2.9 C17.4 5.3 18.6 6.5 21.0 6.8 C18.6 7.1 17.4 8.3 17.1 10.7 C16.8 8.3 15.6 7.1 13.2 6.8 C15.6 6.5 16.8 5.3 17.1 2.9 Z"
        fill="currentColor"
        fillOpacity={0.26}
        strokeWidth={1.45}
      />
    </svg>
  );
}

/** 决策 / Decisions：现代几何平衡天平 */
export function DecisionsIcon({ size = 21, ...props }: NavIconProps) {
  return (
    <svg {...createIconProps(size, props)}>
      <path
        d="M2.9 13.2 H8.5 C8.3 15.1 7.1 16.2 5.7 16.2 C4.3 16.2 3.1 15.1 2.9 13.2 Z M15.5 13.2 H21.1 C20.9 15.1 19.7 16.2 18.3 16.2 C16.9 16.2 15.7 15.1 15.5 13.2 Z"
        fill="currentColor"
        fillOpacity={0.2}
      />
      <path
        d="M5.7 7.1 L3.5 13.2 M5.7 7.1 L7.9 13.2 M18.3 7.1 L16.1 13.2 M18.3 7.1 L20.5 13.2"
        strokeWidth={1.3}
        strokeOpacity={0.7}
      />
      <path d="M4.8 7.1 H19.2 M12 6.8 V19.3" />
      <circle cx="12" cy="5.2" r="1.5" fill="currentColor" fillOpacity={0.24} />
      <path d="M7.5 19.5 H16.5" />
      <path d="M9.0 19.5 C9.8 18.4 14.2 18.4 15.0 19.5" strokeWidth={1.4} />
    </svg>
  );
}

/** 数据 / Enrich：三层立体数据仓 + 增补入库徽标 */
export function DataEnrichIcon({ size = 21, ...props }: NavIconProps) {
  return (
    <svg {...createIconProps(size, props)}>
      <ellipse cx="10.6" cy="6.2" rx="6.5" ry="2.6" fill="currentColor" fillOpacity={0.2} />
      <path d="M4.1 6.2 V16.6 C4.1 18.0 7.0 19.2 10.6 19.2 C11.1 19.2 11.6 19.18 12.1 19.13" />
      <path d="M17.1 6.2 V11.0" />
      <path
        d="M4.1 11.4 C4.1 12.8 7.0 14.0 10.6 14.0 C11.2 14.0 11.8 13.97 12.4 13.9"
        strokeOpacity={0.78}
      />
      <circle cx="17.1" cy="16.7" r="3.9" fill="currentColor" fillOpacity={0.2} />
      <path d="M17.1 15.0 V18.4 M15.4 16.7 H18.8" strokeWidth={1.6} />
    </svg>
  );
}

/** 治理 / Manage：血缘与合规守护盾牌 */
export function GovernanceIcon({ size = 21, ...props }: NavIconProps) {
  return (
    <svg {...createIconProps(size, props)}>
      <path
        d="M12 3.2 L19.1 5.9 V11.3 C19.1 15.9 16.1 19.2 12 20.8 C7.9 19.2 4.9 15.9 4.9 11.3 V5.9 L12 3.2 Z"
        fill="currentColor"
        fillOpacity={0.18}
      />
      <path
        d="M8.8 12.0 L11.0 14.2 L15.4 9.7"
        strokeWidth={1.85}
      />
      <path
        d="M12 5.6 V7.1"
        strokeWidth={1.3}
        strokeOpacity={0.45}
      />
    </svg>
  );
}

/** 本体中心 / Ontology Hub：立体六边形语义晶核 */
export function OntologyHubIcon({ size = 21, ...props }: NavIconProps) {
  return (
    <svg {...createIconProps(size, props)}>
      <path
        d="M12 3.1 L19.7 7.55 L12 12 L4.3 7.55 Z"
        fill="currentColor"
        fillOpacity={0.2}
        stroke="none"
      />
      <path d="M12 3.1 L19.7 7.55 V16.45 L12 20.9 L4.3 16.45 V7.55 Z" />
      <path
        d="M4.3 7.55 L9.9 10.8 M19.7 7.55 L14.1 10.8 M12 20.9 V14.4"
        strokeWidth={1.4}
        strokeOpacity={0.75}
      />
      <circle cx="12" cy="12" r="2.35" fill="currentColor" fillOpacity={0.28} />
      <circle cx="12" cy="3.1" r="0.9" fill="currentColor" stroke="none" />
      <circle cx="4.3" cy="16.45" r="0.9" fill="currentColor" stroke="none" />
      <circle cx="19.7" cy="16.45" r="0.9" fill="currentColor" stroke="none" />
    </svg>
  );
}

/** 模型 / Models：AI 算力芯片 + 神经星芒核心 */
export function ModelsIcon({ size = 21, ...props }: NavIconProps) {
  return (
    <svg {...createIconProps(size, props)}>
      <rect
        x="5.8"
        y="5.8"
        width="12.4"
        height="12.4"
        rx="3"
        fill="currentColor"
        fillOpacity={0.16}
      />
      <path
        d="M9.5 3.1 V5.8 M14.5 3.1 V5.8 M9.5 18.2 V20.9 M14.5 18.2 V20.9 M3.1 9.5 H5.8 M3.1 14.5 H5.8 M18.2 9.5 H20.9 M18.2 14.5 H20.9"
        strokeWidth={1.5}
        strokeOpacity={0.72}
      />
      <path
        d="M12 8.4 C12.3 10.4 13.6 11.7 15.6 12 C13.6 12.3 12.3 13.6 12 15.6 C11.7 13.6 10.4 12.3 8.4 12 C10.4 11.7 11.7 10.4 12 8.4 Z"
        fill="currentColor"
        fillOpacity={0.28}
        strokeWidth={1.45}
      />
    </svg>
  );
}

/** 语言切换图标 */
export function LocaleIcon({ size = 16, ...props }: NavIconProps) {
  return (
    <svg {...createIconProps(size, props)}>
      <circle cx="12" cy="12" r="8.4" fill="currentColor" fillOpacity={0.14} />
      <ellipse cx="12" cy="12" rx="3.8" ry="8.4" strokeWidth={1.35} strokeOpacity={0.78} />
      <path d="M4.2 9.4 H19.8 M4.2 14.6 H19.8" strokeWidth={1.35} strokeOpacity={0.72} />
    </svg>
  );
}
