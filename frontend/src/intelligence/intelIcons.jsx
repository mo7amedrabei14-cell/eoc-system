// Inline icon set for the Intelligence Center.
// Matches the EOC icon language: 24px viewBox, stroke 1.9, round caps/joins,
// no fills. Decorative by default (aria-hidden); pass aria-label to expose one.

const base = {
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.9,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': 'true',
  focusable: 'false',
};

function Svg({ children, label, className = '', ...rest }) {
  return (
    <svg
      {...base}
      className={className}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : 'true'}
      {...rest}
    >
      {children}
    </svg>
  );
}

export const IconSpark = (props) => (
  <Svg {...props}>
    <path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9z" />
    <path d="M18.5 16.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z" />
  </Svg>
);

export const IconGauge = (props) => (
  <Svg {...props}>
    <path d="M4 18a8 8 0 1 1 16 0" />
    <path d="M12 18l4-5.5" />
    <circle cx="12" cy="18" r="1.4" />
  </Svg>
);

export const IconChat = (props) => (
  <Svg {...props}>
    <path d="M20 11.5a7.5 7.5 0 0 1-10.9 6.7L4.5 20l1.4-4.2A7.5 7.5 0 1 1 20 11.5z" />
    <path d="M8.5 11h7M8.5 14h4" />
  </Svg>
);

export const IconSliders = (props) => (
  <Svg {...props}>
    <path d="M5 7h9M18 7h1M5 12h3M12 12h7M5 17h8M17 17h2" />
    <circle cx="16" cy="7" r="2" />
    <circle cx="10" cy="12" r="2" />
    <circle cx="15" cy="17" r="2" />
  </Svg>
);

export const IconTasks = (props) => (
  <Svg {...props}>
    <rect x="5" y="4.5" width="14" height="16" rx="2.5" />
    <path d="M9 3.5h6v3H9z" />
    <path d="M8.5 11l1.6 1.6 3-3M8.5 16.5l1.6 1.6 3-3" />
  </Svg>
);

export const IconUsers = (props) => (
  <Svg {...props}>
    <circle cx="9" cy="8" r="3" />
    <path d="M3.5 19.5c0-3 2.5-5 5.5-5s5.5 2 5.5 5" />
    <path d="M16 5.6a3 3 0 0 1 0 5.3M17.5 14.8c1.9.5 3 2.2 3 4.7" />
  </Svg>
);

export const IconHeart = (props) => (
  <Svg {...props}>
    <path d="M12 19.5s-7-4.2-7-9a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10.5c0 4.8-7 9-7 9z" />
  </Svg>
);

export const IconUserMinus = (props) => (
  <Svg {...props}>
    <circle cx="9.5" cy="8" r="3" />
    <path d="M4 19.5c0-3 2.5-5 5.5-5 1 0 2 .2 2.8.7" />
    <path d="M15 16h5" />
  </Svg>
);

export const IconLayers = (props) => (
  <Svg {...props}>
    <path d="M12 4l8 4-8 4-8-4z" />
    <path d="M4 12l8 4 8-4M4 16l8 4 8-4" />
  </Svg>
);

export const IconSend = (props) => (
  <Svg {...props}>
    <path d="M20 4L10.5 20l-2-6.5L2 11z" />
    <path d="M20 4l-11.5 9.5" />
  </Svg>
);

export const IconMic = (props) => (
  <Svg {...props}>
    <rect x="9" y="3" width="6" height="11" rx="3" />
    <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M8.5 21h7" />
  </Svg>
);

export const IconStop = (props) => (
  <Svg {...props}>
    <rect x="6.5" y="6.5" width="11" height="11" rx="2.2" />
  </Svg>
);

export const IconVolume = (props) => (
  <Svg {...props}>
    <path d="M4.5 9.5h3L12 6v12l-4.5-3.5h-3z" />
    <path d="M15.5 9a4.5 4.5 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11" />
  </Svg>
);

export const IconVolumeOff = (props) => (
  <Svg {...props}>
    <path d="M4.5 9.5h3L12 6v12l-4.5-3.5h-3z" />
    <path d="M16 9.5l5 5M21 9.5l-5 5" />
  </Svg>
);

export const IconPlus = (props) => (
  <Svg {...props}>
    <path d="M12 5v14M5 12h14" />
  </Svg>
);

export const IconClose = (props) => (
  <Svg {...props}>
    <path d="M6 6l12 12M18 6L6 18" />
  </Svg>
);

export const IconBack = (props) => (
  <Svg {...props}>
    <path d="M19 12H5M11 6l-6 6 6 6" />
  </Svg>
);

export const IconCheck = (props) => (
  <Svg {...props}>
    <path d="M5 12.5l4.5 4.5L19 6.5" />
  </Svg>
);

export const IconAlert = (props) => (
  <Svg {...props}>
    <path d="M12 4l8.5 15h-17z" />
    <path d="M12 9.5v4.5M12 17h.01" />
  </Svg>
);

export const IconShield = (props) => (
  <Svg {...props}>
    <path d="M12 3.5l7 2.5v5.5c0 4.2-2.9 7.4-7 9-4.1-1.6-7-4.8-7-9V6z" />
    <path d="M9 12l2 2 4-4" />
  </Svg>
);

export const IconDatabase = (props) => (
  <Svg {...props}>
    <ellipse cx="12" cy="6" rx="7" ry="2.8" />
    <path d="M5 6v6c0 1.6 3.1 2.8 7 2.8s7-1.2 7-2.8V6" />
    <path d="M5 12v6c0 1.6 3.1 2.8 7 2.8s7-1.2 7-2.8v-6" />
  </Svg>
);

export const IconRefresh = (props) => (
  <Svg {...props}>
    <path d="M20 11a8 8 0 0 0-13.7-4.9L4 8.4" />
    <path d="M4 4.5v4h4" />
    <path d="M4 13a8 8 0 0 0 13.7 4.9L20 15.6" />
    <path d="M20 19.5v-4h-4" />
  </Svg>
);

export const IconTable = (props) => (
  <Svg {...props}>
    <rect x="4" y="5" width="16" height="14" rx="2" />
    <path d="M4 10h16M9.5 10v9" />
  </Svg>
);

export const IconFilter = (props) => (
  <Svg {...props}>
    <path d="M4 5.5h16l-6.2 7.3V20l-3.6-2v-5.2z" />
  </Svg>
);

export const IconClock = (props) => (
  <Svg {...props}>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 7.5V12l3 2" />
  </Svg>
);

export const IconArrowDown = (props) => (
  <Svg {...props}>
    <path d="M12 5v14M6 13l6 6 6-6" />
  </Svg>
);

export const IconTrend = (props) => (
  <Svg {...props}>
    <path d="M4 16.5l5-5 3.5 3.5L20 7.5" />
    <path d="M15 7.5h5v5" />
  </Svg>
);

export default {
  IconSpark,
  IconGauge,
  IconChat,
  IconSliders,
  IconTasks,
  IconUsers,
  IconHeart,
  IconUserMinus,
  IconLayers,
  IconSend,
  IconMic,
  IconStop,
  IconVolume,
  IconVolumeOff,
  IconPlus,
  IconClose,
  IconBack,
  IconCheck,
  IconAlert,
  IconShield,
  IconDatabase,
  IconRefresh,
  IconTable,
  IconFilter,
  IconClock,
  IconArrowDown,
  IconTrend,
};
