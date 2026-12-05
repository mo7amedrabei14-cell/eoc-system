// Inline stroke icons for the studio. No icon package: every glyph is a path
// that inherits the current colour and the EOC stroke weight.

const base = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.6,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': true,
  focusable: 'false',
};

function Svg({ size = 20, children, ...rest }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" {...base} {...rest}>
      {children}
    </svg>
  );
}

export const IconSend = (props) => (
  <Svg {...props}>
    <path d="M4.5 12 20 4.5 13.8 20l-1.9-6.4L4.5 12Z" />
  </Svg>
);

export const IconStop = (props) => (
  <Svg {...props}>
    <rect x="7" y="7" width="10" height="10" rx="2" />
  </Svg>
);

export const IconMic = (props) => (
  <Svg {...props}>
    <rect x="9" y="3.5" width="6" height="11" rx="3" />
    <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5" />
  </Svg>
);

export const IconPlus = (props) => (
  <Svg {...props}>
    <path d="M12 5v14M5 12h14" />
  </Svg>
);

export const IconSearch = (props) => (
  <Svg {...props}>
    <circle cx="11" cy="11" r="6.5" />
    <path d="m16 16 4 4" />
  </Svg>
);

export const IconClose = (props) => (
  <Svg {...props}>
    <path d="m6 6 12 12M18 6 6 18" />
  </Svg>
);

export const IconCopy = (props) => (
  <Svg {...props}>
    <rect x="9" y="9" width="10" height="11" rx="2" />
    <path d="M15 9V6.5A2.5 2.5 0 0 0 12.5 4h-6A2.5 2.5 0 0 0 4 6.5v6A2.5 2.5 0 0 0 6.5 15H9" />
  </Svg>
);

export const IconEdit = (props) => (
  <Svg {...props}>
    <path d="M4 20h4l10.5-10.5a2.1 2.1 0 0 0-3-3L5 17v3Z" />
    <path d="m13.5 6.5 3 3" />
  </Svg>
);

export const IconRetry = (props) => (
  <Svg {...props}>
    <path d="M20 12a8 8 0 1 1-2.6-5.9" />
    <path d="M20 4v4.5h-4.5" />
  </Svg>
);

export const IconDownload = (props) => (
  <Svg {...props}>
    <path d="M12 4v11M7.5 11 12 15.5 16.5 11M5 20h14" />
  </Svg>
);

export const IconChevron = (props) => (
  <Svg {...props}>
    <path d="m9 6 6 6-6 6" />
  </Svg>
);

export const IconExit = (props) => (
  <Svg {...props}>
    <path d="M14 5h4a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1h-4" />
    <path d="M10 8.5 6.5 12l3.5 3.5M6.5 12H15" />
  </Svg>
);

export const IconSpark = (props) => (
  <Svg {...props}>
    <path d="M12 3.5 13.7 9l5.5 1.7-5.5 1.7L12 18l-1.7-5.6L4.8 10.7 10.3 9 12 3.5Z" />
    <path d="M18.5 16.5 19.2 18.4 21 19l-1.8.7-.7 1.8-.6-1.8L16 19l1.9-.6.6-1.9Z" />
  </Svg>
);

export const IconCheck = (props) => (
  <Svg {...props}>
    <path d="m5 12.5 4.5 4.5L19 7" />
  </Svg>
);

export const IconTrend = (props) => (
  <Svg {...props}>
    <path d="M4 17.5 9.5 12l3.5 3.5L20 8.5" />
    <path d="M15.5 8.5H20V13" />
  </Svg>
);

export const IconTable = (props) => (
  <Svg {...props}>
    <rect x="4" y="5" width="16" height="14" rx="2" />
    <path d="M4 10h16M10 10v9" />
  </Svg>
);

export const IconShield = (props) => (
  <Svg {...props}>
    <path d="M12 3.5 19 6v6c0 4.1-2.9 7.4-7 8.5-4.1-1.1-7-4.4-7-8.5V6l7-2.5Z" />
    <path d="m9 12 2 2 4-4.5" />
  </Svg>
);

export const IconMenu = (props) => (
  <Svg {...props}>
    <path d="M4 7h16M4 12h16M4 17h10" />
  </Svg>
);

export const IconPause = (props) => (
  <Svg {...props}>
    <path d="M9 6v12M15 6v12" />
  </Svg>
);
