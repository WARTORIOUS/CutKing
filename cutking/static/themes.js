/* CutKing v2.5 — 10 Crisp Themes + OctoKing-Inspired View & Dyslexia Comfort */
(function () {
  "use strict";

  const THEMES = [
    {
      id: "classic-paper",
      name: "Classic Paper",
      tag: "Default",
      isDark: false,
      swatch: "#FCFBF6",
      swatchBorder: "#C8BFA9",
      swatchAccent: "#5E3A99",
      vars: {
        "--bg": "#F5F2EA",
        "--surface": "#FCFBF6",
        "--surface-2": "#F1EDE3",
        "--surface-3": "#E8E2D5",
        "--border": "#DDD6C7",
        "--border-strong": "#C8BFA9",
        "--text": "#23211E",
        "--text-muted": "#544E45",
        "--text-soft": "#625B50",
        "--accent": "#5E3A99",
        "--accent-hover": "#4D2E80",
        "--accent-soft": "#ECE5F6",
        "--accent-text": "#FFFFFF",
        "--ok": "#1F6445",
        "--ok-soft": "#E2F2EA",
        "--warn": "#8D5206",
        "--warn-soft": "#FBF0D9",
        "--warn-stripe": "rgba(182, 114, 14, 0.24)",
        "--cut": "#A63A3A",
        "--cut-bg": "rgba(166, 58, 58, 0.12)",
        "--cut-stripe": "rgba(166, 58, 58, 0.22)",
        "--cut-text": "#6B4C4C",
        "--cat-silence": "#C83E3E",
        "--cat-silence-bg": "rgba(200, 62, 62, 0.15)",
        "--cat-filler": "#C98A08",
        "--cat-filler-bg": "rgba(201, 138, 8, 0.18)",
        "--cat-unnecessary": "#2563EB",
        "--cat-unnecessary-bg": "rgba(37, 99, 235, 0.15)",
        "--cat-manual": "#8B3FA0",
        "--cat-manual-bg": "rgba(139, 63, 160, 0.16)",
        "--proposed-bg": "rgba(186, 120, 16, 0.15)",
        "--proposed-line": "#B5710C",
        "--sel-ring": "#5E3A99",
        "--sel-bg": "rgba(94, 58, 153, 0.14)",
        "--play-bg": "rgba(94, 58, 153, 0.20)",
        "--search-bg": "rgba(224, 168, 22, 0.30)",
        "--search-current-bg": "rgba(217, 119, 6, 0.42)",
        "--wave-bg": "#F3EFE5",
        "--wave-kept": "#5E3A99",
        "--wave-kept-muted": "rgba(94, 58, 153, 0.28)",
        "--wave-ruler": "#5E564B",
        "--wave-grid": "rgba(94, 88, 78, 0.16)",
        "--wave-playhead": "#5E3A99",
        "--shadow": "0 8px 28px rgba(35, 33, 30, 0.12)",
        "--shadow-sm": "0 2px 10px rgba(35, 33, 30, 0.08)",
        "--backdrop": "rgba(35, 33, 30, 0.38)",
        "--focus-ring": "rgba(94, 58, 153, 0.34)",
        "--line-alt-0": "#23211E",
        "--line-alt-1": "#3F3A75",
        "--line-rb-0": "#8E2438",
        "--line-rb-1": "#964B00",
        "--line-rb-2": "#1E6641",
        "--line-rb-3": "#175B78",
        "--line-rb-4": "#2F4898",
        "--line-rb-5": "#6B2D87"
      }
    },
    {
      id: "warm-sepia",
      name: "Warm Sepia",
      tag: "Low Glare",
      isDark: false,
      swatch: "#F5E8CE",
      swatchBorder: "#CBB48C",
      swatchAccent: "#8F5A10",
      vars: {
        "--bg": "#ECDCB9",
        "--surface": "#F5E8CE",
        "--surface-2": "#EBDAB7",
        "--surface-3": "#E0CBA2",
        "--border": "#D1BC94",
        "--border-strong": "#BCA47A",
        "--text": "#332518",
        "--text-muted": "#56412C",
        "--text-soft": "#624C36",
        "--accent": "#85520D",
        "--accent-hover": "#6D420A",
        "--accent-soft": "#EFE0C0",
        "--accent-text": "#FFFDF8",
        "--ok": "#255E3D",
        "--ok-soft": "#DFEBDC",
        "--warn": "#7D4608",
        "--warn-soft": "#F4E1BA",
        "--warn-stripe": "rgba(156, 102, 24, 0.25)",
        "--cut": "#993636",
        "--cut-bg": "rgba(153, 54, 54, 0.13)",
        "--cut-stripe": "rgba(153, 54, 54, 0.22)",
        "--cut-text": "#6B4539",
        "--cat-silence": "#B83232",
        "--cat-silence-bg": "rgba(184, 50, 50, 0.16)",
        "--cat-filler": "#A96E05",
        "--cat-filler-bg": "rgba(169, 110, 5, 0.20)",
        "--cat-unnecessary": "#1F55A8",
        "--cat-unnecessary-bg": "rgba(31, 85, 168, 0.16)",
        "--cat-manual": "#7B378D",
        "--cat-manual-bg": "rgba(123, 55, 141, 0.16)",
        "--proposed-bg": "rgba(156, 102, 24, 0.18)",
        "--proposed-line": "#9C6618",
        "--sel-ring": "#85520D",
        "--sel-bg": "rgba(133, 82, 13, 0.16)",
        "--play-bg": "rgba(133, 82, 13, 0.22)",
        "--search-bg": "rgba(196, 140, 18, 0.30)",
        "--search-current-bg": "rgba(176, 86, 12, 0.42)",
        "--wave-bg": "#EFE1C4",
        "--wave-kept": "#85520D",
        "--wave-kept-muted": "rgba(133, 82, 13, 0.28)",
        "--wave-ruler": "#5A442E",
        "--wave-grid": "rgba(95, 73, 51, 0.17)",
        "--wave-playhead": "#6D420A",
        "--shadow": "0 8px 28px rgba(56, 42, 28, 0.15)",
        "--shadow-sm": "0 2px 10px rgba(56, 42, 28, 0.10)",
        "--backdrop": "rgba(44, 32, 20, 0.42)",
        "--focus-ring": "rgba(133, 82, 13, 0.34)",
        "--line-alt-0": "#332518",
        "--line-alt-1": "#234B69",
        "--line-rb-0": "#8A1E2F",
        "--line-rb-1": "#8C4200",
        "--line-rb-2": "#1D5E3A",
        "--line-rb-3": "#14536E",
        "--line-rb-4": "#25408B",
        "--line-rb-5": "#66287C"
      }
    },
    {
      id: "midnight-ink",
      name: "Midnight Ink",
      tag: "Dark",
      isDark: true,
      swatch: "#1C1E2C",
      swatchBorder: "#3D425E",
      swatchAccent: "#E0C47C",
      vars: {
        "--bg": "#151722",
        "--surface": "#1C1E2C",
        "--surface-2": "#242738",
        "--surface-3": "#2E3247",
        "--border": "#363B52",
        "--border-strong": "#49506E",
        "--text": "#E8EAF4",
        "--text-muted": "#B6BCD4",
        "--text-soft": "#A2A9C4",
        "--accent": "#B492F2",
        "--accent-hover": "#C5A8F7",
        "--accent-soft": "rgba(180, 146, 242, 0.20)",
        "--accent-text": "#171426",
        "--ok": "#6AD09F",
        "--ok-soft": "rgba(106, 208, 159, 0.16)",
        "--warn": "#E0C47C",
        "--warn-soft": "rgba(224, 196, 124, 0.16)",
        "--warn-stripe": "rgba(224, 196, 124, 0.24)",
        "--cut": "#F08286",
        "--cut-bg": "rgba(240, 130, 134, 0.16)",
        "--cut-stripe": "rgba(240, 130, 134, 0.24)",
        "--cut-text": "#B79297",
        "--cat-silence": "#F06A6A",
        "--cat-silence-bg": "rgba(240, 106, 106, 0.20)",
        "--cat-filler": "#F0B93A",
        "--cat-filler-bg": "rgba(240, 185, 58, 0.20)",
        "--cat-unnecessary": "#60A5FA",
        "--cat-unnecessary-bg": "rgba(96, 165, 250, 0.20)",
        "--cat-profanity": "#F472B6",
        "--cat-profanity-bg": "rgba(244, 114, 182, 0.22)",
        "--cat-manual": "#D084EC",
        "--cat-manual-bg": "rgba(208, 132, 236, 0.20)",
        "--proposed-bg": "rgba(224, 196, 124, 0.18)",
        "--proposed-line": "#E0C47C",
        "--sel-ring": "#E0C47C",
        "--sel-bg": "rgba(224, 196, 124, 0.22)",
        "--play-bg": "rgba(180, 146, 242, 0.28)",
        "--search-bg": "rgba(224, 196, 124, 0.28)",
        "--search-current-bg": "rgba(235, 152, 62, 0.44)",
        "--wave-bg": "#181A27",
        "--wave-kept": "#B492F2",
        "--wave-kept-muted": "rgba(180, 146, 242, 0.30)",
        "--wave-ruler": "#B0B6CE",
        "--wave-grid": "rgba(176, 182, 204, 0.15)",
        "--wave-playhead": "#E0C47C",
        "--shadow": "0 10px 32px rgba(6, 7, 14, 0.50)",
        "--shadow-sm": "0 3px 12px rgba(6, 7, 14, 0.34)",
        "--backdrop": "rgba(8, 9, 16, 0.62)",
        "--focus-ring": "rgba(224, 196, 124, 0.40)",
        "--line-alt-0": "#E8EAF4",
        "--line-alt-1": "#A9D6F5",
        "--line-rb-0": "#FF9AA2",
        "--line-rb-1": "#FFC88A",
        "--line-rb-2": "#9CE5B4",
        "--line-rb-3": "#8BE0EE",
        "--line-rb-4": "#A5C4FF",
        "--line-rb-5": "#DAB0FF"
      }
    },
    {
      id: "classic-98",
      name: "Classic '98",
      tag: "Retro",
      isDark: false,
      swatch: "#C0C0C0",
      swatchBorder: "#404040",
      swatchAccent: "#000080",
      vars: {
        "--bg": "#008080",
        "--surface": "#FFFFFF",
        "--surface-2": "#C0C0C0",
        "--surface-3": "#DFDFDF",
        "--border": "#808080",
        "--border-strong": "#000000",
        "--text": "#000000",
        "--text-muted": "#222222",
        "--text-soft": "#404040",
        "--accent": "#000080",
        "--accent-hover": "#0000A8",
        "--accent-soft": "#D8E0F8",
        "--accent-text": "#FFFFFF",
        "--ok": "#006400",
        "--ok-soft": "#DCEFD8",
        "--warn": "#7A4700",
        "--warn-soft": "#FFF2CC",
        "--warn-stripe": "rgba(180, 110, 0, 0.25)",
        "--cut": "#8B0000",
        "--cut-bg": "rgba(170, 0, 0, 0.12)",
        "--cut-stripe": "rgba(170, 0, 0, 0.22)",
        "--cut-text": "#5A3030",
        "--cat-silence": "#C00000",
        "--cat-silence-bg": "rgba(192, 0, 0, 0.16)",
        "--cat-filler": "#B8860B",
        "--cat-filler-bg": "rgba(184, 134, 11, 0.20)",
        "--cat-unnecessary": "#0044CC",
        "--cat-unnecessary-bg": "rgba(0, 68, 204, 0.15)",
        "--cat-manual": "#800080",
        "--cat-manual-bg": "rgba(128, 0, 128, 0.16)",
        "--proposed-bg": "rgba(218, 165, 32, 0.20)",
        "--proposed-line": "#9A6700",
        "--sel-ring": "#000080",
        "--sel-bg": "rgba(0, 0, 128, 0.16)",
        "--play-bg": "rgba(0, 0, 128, 0.22)",
        "--search-bg": "rgba(255, 220, 0, 0.42)",
        "--search-current-bg": "rgba(255, 140, 0, 0.46)",
        "--wave-bg": "#FFFFFF",
        "--wave-kept": "#000080",
        "--wave-kept-muted": "rgba(0, 0, 128, 0.24)",
        "--wave-ruler": "#000000",
        "--wave-grid": "rgba(0, 0, 0, 0.14)",
        "--wave-playhead": "#C00000",
        "--shadow": "2px 2px 0 rgba(0, 0, 0, 0.45)",
        "--shadow-sm": "1px 1px 0 rgba(0, 0, 0, 0.28)",
        "--backdrop": "rgba(0, 0, 0, 0.45)",
        "--focus-ring": "rgba(0, 0, 128, 0.45)",
        "--line-alt-0": "#000000",
        "--line-alt-1": "#000080",
        "--line-rb-0": "#8B0000",
        "--line-rb-1": "#8C4600",
        "--line-rb-2": "#006400",
        "--line-rb-3": "#005577",
        "--line-rb-4": "#00008B",
        "--line-rb-5": "#660080"
      }
    },
    {
      id: "dark",
      name: "Dark",
      tag: "Neutral",
      isDark: true,
      swatch: "#181A1F",
      swatchBorder: "#3A3F4B",
      swatchAccent: "#7CA6FF",
      vars: {
        "--bg": "#121418",
        "--surface": "#181A1F",
        "--surface-2": "#21242B",
        "--surface-3": "#2B2F38",
        "--border": "#343944",
        "--border-strong": "#4A5160",
        "--text": "#E6E8EE",
        "--text-muted": "#B0B5C2",
        "--text-soft": "#9CA2B0",
        "--accent": "#7CA6FF",
        "--accent-hover": "#98B8FF",
        "--accent-soft": "rgba(124, 166, 255, 0.18)",
        "--accent-text": "#0F172A",
        "--ok": "#63C794",
        "--ok-soft": "rgba(99, 199, 148, 0.16)",
        "--warn": "#EBC263",
        "--warn-soft": "rgba(235, 194, 99, 0.16)",
        "--warn-stripe": "rgba(235, 194, 99, 0.24)",
        "--cut": "#F07A7A",
        "--cut-bg": "rgba(240, 122, 122, 0.16)",
        "--cut-stripe": "rgba(240, 122, 122, 0.24)",
        "--cut-text": "#B88C8C",
        "--cat-silence": "#F06464",
        "--cat-silence-bg": "rgba(240, 100, 100, 0.20)",
        "--cat-filler": "#F0B838",
        "--cat-filler-bg": "rgba(240, 184, 56, 0.20)",
        "--cat-unnecessary": "#60A5FA",
        "--cat-unnecessary-bg": "rgba(96, 165, 250, 0.20)",
        "--cat-profanity": "#F472B6",
        "--cat-profanity-bg": "rgba(244, 114, 182, 0.22)",
        "--cat-manual": "#C882EA",
        "--cat-manual-bg": "rgba(200, 130, 234, 0.20)",
        "--proposed-bg": "rgba(235, 194, 99, 0.18)",
        "--proposed-line": "#EBC263",
        "--sel-ring": "#7CA6FF",
        "--sel-bg": "rgba(124, 166, 255, 0.22)",
        "--play-bg": "rgba(124, 166, 255, 0.28)",
        "--search-bg": "rgba(235, 194, 99, 0.28)",
        "--search-current-bg": "rgba(235, 148, 56, 0.44)",
        "--wave-bg": "#15171C",
        "--wave-kept": "#7CA6FF",
        "--wave-kept-muted": "rgba(124, 166, 255, 0.28)",
        "--wave-ruler": "#AAB0BE",
        "--wave-grid": "rgba(176, 181, 194, 0.14)",
        "--wave-playhead": "#EBC263",
        "--shadow": "0 10px 32px rgba(0, 0, 0, 0.50)",
        "--shadow-sm": "0 3px 12px rgba(0, 0, 0, 0.34)",
        "--backdrop": "rgba(8, 10, 14, 0.62)",
        "--focus-ring": "rgba(124, 166, 255, 0.40)",
        "--line-alt-0": "#E6E8EE",
        "--line-alt-1": "#9DC2FF",
        "--line-rb-0": "#FF9898",
        "--line-rb-1": "#FFC882",
        "--line-rb-2": "#8CE0A8",
        "--line-rb-3": "#80DCEB",
        "--line-rb-4": "#9CC0FF",
        "--line-rb-5": "#D6ACFF"
      }
    },
    {
      id: "light",
      name: "Light",
      tag: "Daylight",
      isDark: false,
      swatch: "#FFFFFF",
      swatchBorder: "#CBD2DC",
      swatchAccent: "#2563EB",
      vars: {
        "--bg": "#F1F3F6",
        "--surface": "#FFFFFF",
        "--surface-2": "#F6F8FA",
        "--surface-3": "#EAECEF",
        "--border": "#D8DEE6",
        "--border-strong": "#BCC5D1",
        "--text": "#181C23",
        "--text-muted": "#4B5563",
        "--text-soft": "#5B6472",
        "--accent": "#1D4ED8",
        "--accent-hover": "#1E40AF",
        "--accent-soft": "#E6EEFF",
        "--accent-text": "#FFFFFF",
        "--ok": "#166534",
        "--ok-soft": "#DCFCE7",
        "--warn": "#92400E",
        "--warn-soft": "#FEF3C7",
        "--warn-stripe": "rgba(180, 110, 10, 0.22)",
        "--cut": "#B91C1C",
        "--cut-bg": "rgba(185, 28, 28, 0.11)",
        "--cut-stripe": "rgba(185, 28, 28, 0.20)",
        "--cut-text": "#6B4444",
        "--cat-silence": "#DC2626",
        "--cat-silence-bg": "rgba(220, 38, 38, 0.14)",
        "--cat-filler": "#CA8A04",
        "--cat-filler-bg": "rgba(202, 138, 4, 0.18)",
        "--cat-unnecessary": "#2563EB",
        "--cat-unnecessary-bg": "rgba(37, 99, 235, 0.14)",
        "--cat-manual": "#9333EA",
        "--cat-manual-bg": "rgba(147, 51, 234, 0.15)",
        "--proposed-bg": "rgba(202, 138, 4, 0.16)",
        "--proposed-line": "#B45309",
        "--sel-ring": "#1D4ED8",
        "--sel-bg": "rgba(29, 78, 216, 0.14)",
        "--play-bg": "rgba(29, 78, 216, 0.20)",
        "--search-bg": "rgba(250, 204, 21, 0.34)",
        "--search-current-bg": "rgba(249, 115, 22, 0.38)",
        "--wave-bg": "#F7F9FB",
        "--wave-kept": "#1D4ED8",
        "--wave-kept-muted": "rgba(29, 78, 216, 0.24)",
        "--wave-ruler": "#4B5563",
        "--wave-grid": "rgba(75, 85, 99, 0.14)",
        "--wave-playhead": "#1D4ED8",
        "--shadow": "0 8px 28px rgba(15, 23, 42, 0.12)",
        "--shadow-sm": "0 2px 10px rgba(15, 23, 42, 0.08)",
        "--backdrop": "rgba(15, 23, 42, 0.36)",
        "--focus-ring": "rgba(29, 78, 216, 0.34)",
        "--line-alt-0": "#181C23",
        "--line-alt-1": "#1E40AF",
        "--line-rb-0": "#991B1B",
        "--line-rb-1": "#9A3412",
        "--line-rb-2": "#166534",
        "--line-rb-3": "#155E75",
        "--line-rb-4": "#1E40AF",
        "--line-rb-5": "#6B21A8"
      }
    },
    {
      id: "soft-cream",
      name: "Soft Cream",
      tag: "Dyslexia",
      isDark: false,
      swatch: "#FDF6E3",
      swatchBorder: "#D4C8AB",
      swatchAccent: "#246E69",
      vars: {
        "--bg": "#F5ECD4",
        "--surface": "#FDF6E3",
        "--surface-2": "#F3EBD6",
        "--surface-3": "#E8DFC7",
        "--border": "#D9CEB4",
        "--border-strong": "#C3B699",
        "--text": "#262928",
        "--text-muted": "#4B504E",
        "--text-soft": "#565C5A",
        "--accent": "#1F625E",
        "--accent-hover": "#174B48",
        "--accent-soft": "#DFEFEC",
        "--accent-text": "#FFFFFF",
        "--ok": "#216141",
        "--ok-soft": "#DFF0E7",
        "--warn": "#8A5308",
        "--warn-soft": "#F7E9C8",
        "--warn-stripe": "rgba(166, 108, 16, 0.24)",
        "--cut": "#A23A3E",
        "--cut-bg": "rgba(162, 58, 62, 0.12)",
        "--cut-stripe": "rgba(162, 58, 62, 0.22)",
        "--cut-text": "#694B4C",
        "--cat-silence": "#C2363B",
        "--cat-silence-bg": "rgba(194, 54, 59, 0.15)",
        "--cat-filler": "#B97D06",
        "--cat-filler-bg": "rgba(185, 125, 6, 0.18)",
        "--cat-unnecessary": "#215EA8",
        "--cat-unnecessary-bg": "rgba(33, 94, 168, 0.15)",
        "--cat-manual": "#7D3C98",
        "--cat-manual-bg": "rgba(125, 60, 152, 0.15)",
        "--proposed-bg": "rgba(176, 114, 16, 0.16)",
        "--proposed-line": "#9E630B",
        "--sel-ring": "#1F625E",
        "--sel-bg": "rgba(31, 98, 94, 0.15)",
        "--play-bg": "rgba(31, 98, 94, 0.22)",
        "--search-bg": "rgba(218, 164, 24, 0.28)",
        "--search-current-bg": "rgba(210, 110, 16, 0.40)",
        "--wave-bg": "#F5ECD6",
        "--wave-kept": "#1F625E",
        "--wave-kept-muted": "rgba(31, 98, 94, 0.28)",
        "--wave-ruler": "#4D5351",
        "--wave-grid": "rgba(83, 88, 86, 0.16)",
        "--wave-playhead": "#174B48",
        "--shadow": "0 8px 28px rgba(46, 49, 48, 0.12)",
        "--shadow-sm": "0 2px 10px rgba(46, 49, 48, 0.08)",
        "--backdrop": "rgba(38, 42, 41, 0.38)",
        "--focus-ring": "rgba(31, 98, 94, 0.32)",
        "--line-alt-0": "#262928",
        "--line-alt-1": "#1C5668",
        "--line-rb-0": "#8E2232",
        "--line-rb-1": "#944800",
        "--line-rb-2": "#1D613F",
        "--line-rb-3": "#145770",
        "--line-rb-4": "#294692",
        "--line-rb-5": "#682B80"
      }
    },
    {
      id: "sage-mist",
      name: "Sage Mist",
      tag: "Dyslexia",
      isDark: false,
      swatch: "#EDF4EC",
      swatchBorder: "#B8CCB6",
      swatchAccent: "#286546",
      vars: {
        "--bg": "#E1ECE0",
        "--surface": "#EDF4EC",
        "--surface-2": "#E3EDE2",
        "--surface-3": "#D5E3D4",
        "--border": "#C2D3C0",
        "--border-strong": "#A9BEA7",
        "--text": "#1D2B21",
        "--text-muted": "#405246",
        "--text-soft": "#4A5E50",
        "--accent": "#235B3F",
        "--accent-hover": "#1A4530",
        "--accent-soft": "#D8EBDE",
        "--accent-text": "#FFFFFF",
        "--ok": "#1E5B3C",
        "--ok-soft": "#D6EBD9",
        "--warn": "#835008",
        "--warn-soft": "#F4E8C7",
        "--warn-stripe": "rgba(162, 104, 16, 0.24)",
        "--cut": "#9E3939",
        "--cut-bg": "rgba(158, 57, 57, 0.12)",
        "--cut-stripe": "rgba(158, 57, 57, 0.22)",
        "--cut-text": "#5E4A4A",
        "--cat-silence": "#BC3434",
        "--cat-silence-bg": "rgba(188, 52, 52, 0.15)",
        "--cat-filler": "#B47A06",
        "--cat-filler-bg": "rgba(180, 122, 6, 0.18)",
        "--cat-unnecessary": "#215BA0",
        "--cat-unnecessary-bg": "rgba(33, 91, 160, 0.15)",
        "--cat-manual": "#7B3A90",
        "--cat-manual-bg": "rgba(123, 58, 144, 0.15)",
        "--proposed-bg": "rgba(166, 108, 16, 0.16)",
        "--proposed-line": "#9A600B",
        "--sel-ring": "#235B3F",
        "--sel-bg": "rgba(35, 91, 63, 0.15)",
        "--play-bg": "rgba(35, 91, 63, 0.22)",
        "--search-bg": "rgba(216, 162, 22, 0.28)",
        "--search-current-bg": "rgba(206, 108, 14, 0.42)",
        "--wave-bg": "#E4EEE3",
        "--wave-kept": "#235B3F",
        "--wave-kept-muted": "rgba(35, 91, 63, 0.28)",
        "--wave-ruler": "#425447",
        "--wave-grid": "rgba(70, 88, 76, 0.16)",
        "--wave-playhead": "#1A4530",
        "--shadow": "0 8px 28px rgba(34, 48, 38, 0.12)",
        "--shadow-sm": "0 2px 10px rgba(34, 48, 38, 0.08)",
        "--backdrop": "rgba(30, 42, 34, 0.38)",
        "--focus-ring": "rgba(35, 91, 63, 0.32)",
        "--line-alt-0": "#1D2B21",
        "--line-alt-1": "#234966",
        "--line-rb-0": "#8A202D",
        "--line-rb-1": "#8C4600",
        "--line-rb-2": "#1A5B36",
        "--line-rb-3": "#14536A",
        "--line-rb-4": "#264488",
        "--line-rb-5": "#64297B"
      }
    },
    {
      id: "soft-sky",
      name: "Soft Sky",
      tag: "Dyslexia",
      isDark: false,
      swatch: "#EDF3FA",
      swatchBorder: "#B4C8DE",
      swatchAccent: "#25588F",
      vars: {
        "--bg": "#E1EAF4",
        "--surface": "#EDF3FA",
        "--surface-2": "#E3ECF6",
        "--surface-3": "#D4E1EF",
        "--border": "#C0D0E2",
        "--border-strong": "#A4BAD2",
        "--text": "#1A2636",
        "--text-muted": "#404F63",
        "--text-soft": "#4A5B72",
        "--accent": "#215085",
        "--accent-hover": "#183E69",
        "--accent-soft": "#D9E6F5",
        "--accent-text": "#FFFFFF",
        "--ok": "#1D5E43",
        "--ok-soft": "#D8ECE3",
        "--warn": "#855008",
        "--warn-soft": "#F6EAD0",
        "--warn-stripe": "rgba(166, 108, 16, 0.24)",
        "--cut": "#A23A40",
        "--cut-bg": "rgba(162, 58, 64, 0.12)",
        "--cut-stripe": "rgba(162, 58, 64, 0.22)",
        "--cut-text": "#5F4A50",
        "--cat-silence": "#C0343B",
        "--cat-silence-bg": "rgba(192, 52, 59, 0.15)",
        "--cat-filler": "#B47806",
        "--cat-filler-bg": "rgba(180, 120, 6, 0.18)",
        "--cat-unnecessary": "#1D5BB0",
        "--cat-unnecessary-bg": "rgba(29, 91, 176, 0.15)",
        "--cat-manual": "#7D3796",
        "--cat-manual-bg": "rgba(125, 55, 150, 0.15)",
        "--proposed-bg": "rgba(168, 108, 16, 0.16)",
        "--proposed-line": "#9A600B",
        "--sel-ring": "#215085",
        "--sel-bg": "rgba(33, 80, 133, 0.15)",
        "--play-bg": "rgba(33, 80, 133, 0.22)",
        "--search-bg": "rgba(218, 166, 22, 0.28)",
        "--search-current-bg": "rgba(212, 112, 14, 0.42)",
        "--wave-bg": "#E4EDF7",
        "--wave-kept": "#215085",
        "--wave-kept-muted": "rgba(33, 80, 133, 0.28)",
        "--wave-ruler": "#425266",
        "--wave-grid": "rgba(70, 85, 105, 0.16)",
        "--wave-playhead": "#183E69",
        "--shadow": "0 8px 28px rgba(30, 42, 58, 0.12)",
        "--shadow-sm": "0 2px 10px rgba(30, 42, 58, 0.08)",
        "--backdrop": "rgba(26, 36, 50, 0.38)",
        "--focus-ring": "rgba(33, 80, 133, 0.32)",
        "--line-alt-0": "#1A2636",
        "--line-alt-1": "#1A4D70",
        "--line-rb-0": "#8E1E2E",
        "--line-rb-1": "#8C4200",
        "--line-rb-2": "#1A5C38",
        "--line-rb-3": "#12506A",
        "--line-rb-4": "#223F8A",
        "--line-rb-5": "#64267E"
      }
    },
    {
      id: "dusk-lavender",
      name: "Dusk Lavender",
      tag: "Calm",
      isDark: false,
      swatch: "#F4EFF8",
      swatchBorder: "#C8B8D6",
      swatchAccent: "#613898",
      vars: {
        "--bg": "#EAE2F2",
        "--surface": "#F4EFF8",
        "--surface-2": "#ECE5F3",
        "--surface-3": "#DFD5E9",
        "--border": "#CEC1DA",
        "--border-strong": "#B6A5C6",
        "--text": "#261E32",
        "--text-muted": "#4F4560",
        "--text-soft": "#5C516F",
        "--accent": "#5A338F",
        "--accent-hover": "#462670",
        "--accent-soft": "#E4D9F2",
        "--accent-text": "#FFFFFF",
        "--ok": "#1F5E44",
        "--ok-soft": "#DAEDE4",
        "--warn": "#875008",
        "--warn-soft": "#F6E9CE",
        "--warn-stripe": "rgba(170, 108, 18, 0.24)",
        "--cut": "#A23A4A",
        "--cut-bg": "rgba(162, 58, 74, 0.12)",
        "--cut-stripe": "rgba(162, 58, 74, 0.22)",
        "--cut-text": "#684B59",
        "--cat-silence": "#C03448",
        "--cat-silence-bg": "rgba(192, 52, 72, 0.15)",
        "--cat-filler": "#B47806",
        "--cat-filler-bg": "rgba(180, 120, 6, 0.18)",
        "--cat-unnecessary": "#215CA8",
        "--cat-unnecessary-bg": "rgba(33, 92, 168, 0.15)",
        "--cat-manual": "#7D30A0",
        "--cat-manual-bg": "rgba(125, 48, 160, 0.16)",
        "--proposed-bg": "rgba(174, 110, 16, 0.16)",
        "--proposed-line": "#9F610C",
        "--sel-ring": "#5A338F",
        "--sel-bg": "rgba(90, 51, 143, 0.15)",
        "--play-bg": "rgba(90, 51, 143, 0.22)",
        "--search-bg": "rgba(218, 164, 24, 0.28)",
        "--search-current-bg": "rgba(210, 110, 14, 0.42)",
        "--wave-bg": "#ECE5F3",
        "--wave-kept": "#5A338F",
        "--wave-kept-muted": "rgba(90, 51, 143, 0.28)",
        "--wave-ruler": "#504661",
        "--wave-grid": "rgba(85, 75, 102, 0.16)",
        "--wave-playhead": "#462670",
        "--shadow": "0 8px 28px rgba(42, 34, 54, 0.13)",
        "--shadow-sm": "0 2px 10px rgba(42, 34, 54, 0.08)",
        "--backdrop": "rgba(34, 26, 46, 0.40)",
        "--focus-ring": "rgba(90, 51, 143, 0.34)",
        "--line-alt-0": "#261E32",
        "--line-alt-1": "#3D3178",
        "--line-rb-0": "#8E1F36",
        "--line-rb-1": "#904600",
        "--line-rb-2": "#1A5F3D",
        "--line-rb-3": "#145470",
        "--line-rb-4": "#2B4392",
        "--line-rb-5": "#662684"
      }
    }
  ];

  const FONT_FAMILIES = {
    "sans": {
      label: "Clean Sans",
      stack: '"Segoe UI", system-ui, -apple-system, Roboto, "Helvetica Neue", Arial, sans-serif'
    },
    "rounded": {
      label: "Rounded",
      stack: '"Trebuchet MS", "Verdana", "Segoe UI", system-ui, sans-serif'
    },
    "serif": {
      label: "Serif",
      stack: 'Georgia, "Cambria", "Times New Roman", serif'
    },
    "mono": {
      label: "Monospace",
      stack: 'ui-monospace, "Cascadia Code", "Consolas", "Courier New", monospace'
    }
  };

  const LINE_HEIGHTS = {
    "1.35": { label: "Single", value: 1.35 },
    "1.55": { label: "Normal", value: 1.55 },
    "1.90": { label: "1.5x", value: 1.90 },
    "2.30": { label: "Double", value: 2.30 }
  };

  const PARA_SPACINGS = {
    "normal": { label: "Normal", value: "0.95em" },
    "1.5x": { label: "1.5x", value: "1.45em" },
    "double": { label: "Double", value: "2.05em" }
  };

  const COL_WIDTHS = {
    "narrow": { label: "Narrow", value: "58ch" },
    "comfort": { label: "Comfort", value: "76ch" },
    "wide": { label: "Wide", value: "100%" }
  };

  const DEFAULT_PREFS = {
    theme: "classic-paper",
    font_size: 16,
    col_width: "comfort",
    line_height: 1.55,
    para_spacing: "normal",
    font_family: "sans",
    open_spacing: false,
    line_colors: "off", // "off" | "alternating" | "rainbow"
    dim_cuts: true,
    collapse_cuts: false,
    follow_playhead: false,
    show_timestamps: true,
    bees_enabled: true,
    wave_rainbow: false,
    snap_to_frames: true,
    break_every_6_lines: true
  };

  const STORAGE_KEY = "cutking_ui_prefs_v2";

  let currentPrefs = Object.assign({}, DEFAULT_PREFS);
  let changeListeners = [];
  let saveTimer = null;

  function findTheme(themeId) {
    return THEMES.find(t => t.id === themeId) || THEMES[0];
  }

  function applyPrefsToDOM(prefs) {
    const root = document.documentElement;
    const theme = findTheme(prefs.theme);
    root.dataset.theme = theme.id;
    root.dataset.themeMode = theme.isDark ? "dark" : "light";
    root.dataset.lineColors = prefs.line_colors || "off";

    Object.entries(theme.vars).forEach(([key, val]) => {
      root.style.setProperty(key, val);
    });

    const fontSize = Math.max(14, Math.min(26, Number(prefs.font_size) || 16));
    const lineHeight = Number(prefs.line_height) || 1.55;
    const paraCfg = PARA_SPACINGS[prefs.para_spacing] || PARA_SPACINGS.normal;
    const fontCfg = FONT_FAMILIES[prefs.font_family] || FONT_FAMILIES.sans;
    const colCfg = COL_WIDTHS[prefs.col_width] || COL_WIDTHS.comfort;

    root.style.setProperty("--tr-font-size", fontSize + "px");
    root.style.setProperty("--tr-line-height", String(lineHeight));
    root.style.setProperty("--tr-para-gap", paraCfg.value);
    root.style.setProperty("--tr-font-family", fontCfg.stack);
    root.style.setProperty("--tr-col-width", colCfg.value);
    root.style.setProperty("--tr-letter-spacing", prefs.open_spacing ? "0.045em" : "0em");
    root.style.setProperty("--tr-word-spacing", prefs.open_spacing ? "0.14em" : "0em");

    root.classList.toggle("open-spacing", Boolean(prefs.open_spacing));
  }

  function saveLocal(prefs) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    } catch (_) {}
  }

  function loadLocal() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function scheduleServerSave(prefs) {
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      fetch("/api/ui-prefs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(prefs)
      }).catch(() => {});
    }, 250);
  }

  function emitChange() {
    const theme = findTheme(currentPrefs.theme);
    changeListeners.forEach(fn => {
      try { fn(Object.assign({}, currentPrefs), theme); } catch (_) {}
    });
  }

  function normalizePrefs(raw) {
    const merged = Object.assign({}, DEFAULT_PREFS, raw || {});
    if (!THEMES.some(t => t.id === merged.theme)) {
      merged.theme = "classic-paper";
    }
    if (!COL_WIDTHS[merged.col_width]) merged.col_width = "comfort";
    if (!FONT_FAMILIES[merged.font_family]) merged.font_family = "sans";
    if (!PARA_SPACINGS[merged.para_spacing]) merged.para_spacing = "normal";
    if (!["off", "alternating", "rainbow"].includes(merged.line_colors)) {
      merged.line_colors = "off";
    }
    merged.font_size = Math.max(14, Math.min(26, Number(merged.font_size) || 16));
    merged.bees_enabled = merged.bees_enabled !== false;
    merged.wave_rainbow = Boolean(merged.wave_rainbow);
    merged.break_every_6_lines = merged.break_every_6_lines !== false;
    merged.snap_to_frames = merged.snap_to_frames !== false;
    return merged;
  }

  function updatePrefs(patch, options) {
    const opts = options || {};
    currentPrefs = normalizePrefs(Object.assign({}, currentPrefs, patch || {}));
    applyPrefsToDOM(currentPrefs);
    saveLocal(currentPrefs);
    if (!opts.skipServer) {
      scheduleServerSave(currentPrefs);
    }
    emitChange();
    return Object.assign({}, currentPrefs);
  }

  async function initPrefs() {
    const local = loadLocal();
    if (local) {
      currentPrefs = normalizePrefs(local);
    }
    applyPrefsToDOM(currentPrefs);

    try {
      const resp = await fetch("/api/ui-prefs");
      if (resp.ok) {
        const serverPrefs = await resp.json();
        if (serverPrefs && typeof serverPrefs === "object") {
          const merged = normalizePrefs(Object.assign({}, serverPrefs));
          if (local && local.theme && THEMES.some(t => t.id === local.theme) && !serverPrefs.theme) {
            merged.theme = local.theme;
          }
          currentPrefs = merged;
          applyPrefsToDOM(currentPrefs);
          saveLocal(currentPrefs);
        }
      }
    } catch (_) {}
    emitChange();
    return Object.assign({}, currentPrefs);
  }

  function getTheme() {
    return findTheme(currentPrefs.theme);
  }

  function getPrefs() {
    return Object.assign({}, currentPrefs);
  }

  function getCssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function onChange(fn) {
    if (typeof fn === "function") changeListeners.push(fn);
  }

  window.CutKingThemes = {
    THEMES,
    FONT_FAMILIES,
    LINE_HEIGHTS,
    PARA_SPACINGS,
    COL_WIDTHS,
    DEFAULT_PREFS,
    initPrefs,
    updatePrefs,
    getPrefs,
    getTheme,
    getCssVar,
    onChange
  };
})();
