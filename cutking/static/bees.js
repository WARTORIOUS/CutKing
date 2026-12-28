/* CutKing v2.5 — Rainbow Honey Bees Waiting Mini-Game (Smooth Fade In/Out) */
(function () {
  "use strict";

  const RAINBOW = [
    "#FF6B8B", "#FFA94D", "#FFD43B", "#69DB7C", "#4DABF7", "#B197FC", "#F783AC"
  ];

  const MILESTONES = [
    { min: 25, label: "CutKing Royalty!" },
    { min: 15, label: "Rainbow Beekeeper!" },
    { min: 8,  label: "Honey Hero!" },
    { min: 3,  label: "Sweet Helper!" },
    { min: 1,  label: "Yum! Rainbow Honey!" },
    { min: 0,  label: "Click a bee to feed it!" }
  ];

  function milestoneFor(count) {
    for (const m of MILESTONES) {
      if (count >= m.min) return m.label;
    }
    return MILESTONES[MILESTONES.length - 1].label;
  }

  class CutKingBees {
    constructor(canvas, badgeEl, options) {
      this.canvas = canvas;
      this.ctx = canvas ? canvas.getContext("2d") : null;
      this.badge = badgeEl;
      this.opts = options || {};
      this.onFedChange = this.opts.onFedChange || function () {};

      this.enabled = true;
      this.jobActive = false;
      this.manualActive = false;
      this.running = false;
      this.fadingOut = false;
      this.masterAlpha = 0;
      this.targetAlpha = 0;
      this.fadeInDuration = 0.6;
      this.fadeOutDuration = 0.75;
      this.fedCount = 0;
      this._badgeHideTimer = null;

      this.bees = [];
      this.particles = [];
      this.rafId = null;
      this.lastTime = 0;
      this.width = window.innerWidth;
      this.height = window.innerHeight;
      this.dpr = Math.max(1, window.devicePixelRatio || 1);

      this._onResize = () => this.resize();
      this._onPointerDown = evt => this._handlePointerDown(evt);
      this._onClickCapture = evt => this._handleClickCapture(evt);
      this._lastBeeHitAt = 0;

      window.addEventListener("resize", this._onResize);
      // Capture-phase listeners intercept ONLY clicks that land directly on a flying bee
      // so clicking a bee over the transcript feeds it without opening a word popover.
      window.addEventListener("pointerdown", this._onPointerDown, true);
      window.addEventListener("click", this._onClickCapture, true);
      this.resize();
    }

    resize() {
      if (!this.canvas || !this.ctx) return;
      this.width = window.innerWidth;
      this.height = window.innerHeight;
      this.dpr = Math.max(1, window.devicePixelRatio || 1);
      this.canvas.width = Math.floor(this.width * this.dpr);
      this.canvas.height = Math.floor(this.height * this.dpr);
      this.canvas.style.width = this.width + "px";
      this.canvas.style.height = this.height + "px";
      this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    }

    setEnabled(flag) {
      this.enabled = Boolean(flag);
      this._syncState();
    }

    setJobActive(flag) {
      this.jobActive = Boolean(flag);
      this._syncState();
    }

    setManualActive(flag) {
      this.manualActive = Boolean(flag);
      this._syncState();
    }

    toggleManual() {
      this.manualActive = !this.manualActive;
      this._syncState();
      return this.manualActive;
    }

    isActive() {
      return this.running;
    }

    getAlpha() {
      return this.masterAlpha;
    }

    getFedCount() {
      return this.fedCount;
    }

    getBeePositions() {
      return this.bees.map(b => ({ x: b.x, y: b.y, r: b.hitRadius }));
    }

    _syncState() {
      const shouldRun = this.manualActive || (this.enabled && this.jobActive);
      if (shouldRun && !this.running) {
        this._start();
      } else if (!shouldRun && this.running) {
        this._stop();
      }
      if (this.opts.onStateChange) {
        this.opts.onStateChange(this.running, this.manualActive);
      }
    }

    _spawnBee(index) {
      const w = Math.max(400, this.width);
      const h = Math.max(300, this.height);
      const goRight = Math.random() >= 0.4;
      const startX = goRight
        ? 90 + (index * 155) % Math.max(220, w - 180)
        : w - 90 - (index * 140) % Math.max(220, w - 180);
      const startY = 95 + ((index * 97) % Math.max(160, h - 290));
      const speed = 58 + Math.random() * 52;
      return {
        id: index + 1,
        x: startX,
        y: startY,
        vx: goRight ? speed : -speed,
        vy: (Math.random() - 0.5) * 28,
        baseY: startY,
        phase: Math.random() * Math.PI * 2,
        wingPhase: Math.random() * Math.PI * 2,
        scale: 0.92 + Math.random() * 0.24,
        hitRadius: 34,
        rainbowTimer: 0,
        spinTimer: 0,
        trail: []
      };
    }

    _start() {
      this.running = true;
      this.fadingOut = false;
      this.targetAlpha = 1;
      if (this._badgeHideTimer) {
        clearTimeout(this._badgeHideTimer);
        this._badgeHideTimer = null;
      }
      this.resize();
      if (this.canvas) {
        this.canvas.hidden = false;
        this.canvas.style.opacity = String(this._easedAlpha());
      }
      if (!this.bees.length) {
        const count = 6;
        for (let i = 0; i < count; i++) {
          this.bees.push(this._spawnBee(i));
        }
      }
      this._updateBadge();
      if (this.badge) {
        this.badge.hidden = false;
        requestAnimationFrame(() => {
          if (this.running && this.badge) {
            this.badge.classList.add("is-visible");
          }
        });
      }
      if (this.rafId === null) {
        this.lastTime = performance.now();
        this.rafId = requestAnimationFrame(now => this._tick(now));
      }
    }

    _easedAlpha() {
      const a = Math.max(0, Math.min(1, this.masterAlpha));
      return a * a * (3 - 2 * a);
    }

    _tick(now) {
      const dt = Math.min(0.05, Math.max(0.001, (now - this.lastTime) / 1000));
      this.lastTime = now;

      if (this.targetAlpha > this.masterAlpha) {
        this.masterAlpha = Math.min(1, this.masterAlpha + dt / this.fadeInDuration);
      } else if (this.targetAlpha < this.masterAlpha) {
        this.masterAlpha = Math.max(0, this.masterAlpha - dt / this.fadeOutDuration);
      }

      if (this.canvas) {
        this.canvas.style.opacity = this._easedAlpha().toFixed(4);
      }

      if (this.fadingOut && this.masterAlpha <= 0.005) {
        this._finishStop();
        return;
      }

      this._update(dt);
      this._draw(now / 1000);
      this.rafId = requestAnimationFrame(ts => this._tick(ts));
    }

    _stop() {
      this.running = false;
      this.targetAlpha = 0;
      this.fadingOut = true;
      if (this.badge) {
        this.badge.classList.remove("is-visible");
      }
      if (this._badgeHideTimer) clearTimeout(this._badgeHideTimer);
      this._badgeHideTimer = setTimeout(() => {
        if (!this.running && this.badge) this.badge.hidden = true;
      }, 480);

      if (this.masterAlpha <= 0.005 || this.rafId === null) {
        this._finishStop();
      }
    }

    _finishStop() {
      if (this.rafId !== null) {
        cancelAnimationFrame(this.rafId);
        this.rafId = null;
      }
      this.fadingOut = false;
      this.masterAlpha = 0;
      this.bees = [];
      this.particles = [];
      if (this.ctx) {
        this.ctx.clearRect(0, 0, this.width, this.height);
      }
      if (this.canvas) {
        this.canvas.style.opacity = "0";
        this.canvas.hidden = true;
      }
      if (this.badge) {
        this.badge.classList.remove("is-visible");
        this.badge.hidden = true;
      }
    }

    _updateBadge() {
      if (!this.badge) return;
      if (this.running) this.badge.hidden = false;
      const countEl = this.badge.querySelector("[data-bee-count]");
      const labelEl = this.badge.querySelector("[data-bee-label]");
      if (countEl) countEl.textContent = String(this.fedCount);
      if (labelEl) labelEl.textContent = milestoneFor(this.fedCount);
    }

    _handlePointerDown(evt) {
      if (!this.running || evt.button !== 0) return;
      const x = evt.clientX;
      const y = evt.clientY;
      const tag = evt.target && evt.target.tagName ? evt.target.tagName.toLowerCase() : "";
      if (tag === "button" || tag === "input" || tag === "select" || tag === "textarea" || tag === "a") {
        return;
      }
      for (let i = 0; i < this.bees.length; i++) {
        const b = this.bees[i];
        const dx = x - b.x;
        const dy = y - b.y;
        if (dx * dx + dy * dy <= b.hitRadius * b.hitRadius) {
          this._lastBeeHitAt = performance.now();
          evt.stopPropagation();
          evt.preventDefault();
          this.feedBee(b);
          return;
        }
      }
    }

    _handleClickCapture(evt) {
      if (this._lastBeeHitAt && performance.now() - this._lastBeeHitAt < 250) {
        evt.stopPropagation();
        evt.preventDefault();
        this._lastBeeHitAt = 0;
      }
    }

    feedBee(bee) {
      this.fedCount += 1;
      bee.rainbowTimer = 3.2;
      bee.spinTimer = 0.65;
      bee.vy = -65;

      // Pastel rainbow droplets, stars & tiny hearts burst
      for (let i = 0; i < 18; i++) {
        const angle = (Math.PI * 2 * i) / 18 + (Math.random() - 0.5) * 0.25;
        const speed = 55 + Math.random() * 115;
        this.particles.push({
          x: bee.x,
          y: bee.y,
          vx: Math.cos(angle) * speed,
          vy: Math.sin(angle) * speed - 25,
          life: 0.75 + Math.random() * 0.45,
          maxLife: 1.15,
          size: 4 + Math.random() * 4.5,
          color: RAINBOW[i % RAINBOW.length],
          shape: i % 4 === 0 ? "heart" : (i % 3 === 0 ? "star" : "drop")
        });
      }
      this._updateBadge();
      if (this.badge) {
        this.badge.classList.remove("pop");
        void this.badge.offsetWidth;
        this.badge.classList.add("pop");
      }
      this.onFedChange(this.fedCount, milestoneFor(this.fedCount));
    }

    _update(dt) {
      const w = this.width;
      const h = this.height;
      const topPad = 76;
      const bottomPad = Math.max(200, h - 196);

      for (const b of this.bees) {
        b.phase += dt * 2.4;
        b.wingPhase += dt * 36;
        if (b.rainbowTimer > 0) b.rainbowTimer = Math.max(0, b.rainbowTimer - dt);
        if (b.spinTimer > 0) b.spinTimer = Math.max(0, b.spinTimer - dt);

        b.x += b.vx * dt;
        b.y += b.vy * dt + Math.sin(b.phase) * 26 * dt;
        b.vy *= 0.96;

        // Soft vertical homing toward safe flying zone
        if (b.y < topPad) b.vy += 120 * dt;
        if (b.y > bottomPad) b.vy -= 120 * dt;

        // Wrap / bounce gently horizontally
        if (b.x > w + 50) {
          b.x = -42;
          b.y = topPad + Math.random() * Math.max(80, bottomPad - topPad);
        } else if (b.x < -50) {
          b.x = w + 42;
          b.y = topPad + Math.random() * Math.max(80, bottomPad - topPad);
        }

        // Maintain glowing rainbow trail after being fed
        if (b.rainbowTimer > 0) {
          b.trail.push({ x: b.x, y: b.y, life: 0.75 });
          if (b.trail.length > 26) b.trail.shift();
        }
        for (let i = b.trail.length - 1; i >= 0; i--) {
          b.trail[i].life -= dt;
          if (b.trail[i].life <= 0) b.trail.splice(i, 1);
        }
      }

      for (let i = this.particles.length - 1; i >= 0; i--) {
        const p = this.particles[i];
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.vy += 150 * dt; // soft gravity
        p.life -= dt;
        if (p.life <= 0) this.particles.splice(i, 1);
      }
    }

    _drawParticle(ctx, p) {
      const alpha = Math.max(0, Math.min(1, p.life / (p.maxLife * 0.7)));
      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.translate(p.x, p.y);
      ctx.fillStyle = p.color;

      if (p.shape === "heart") {
        const s = p.size * 0.55;
        ctx.beginPath();
        ctx.moveTo(0, s);
        ctx.bezierCurveTo(-s * 1.4, -s * 0.2, -s * 0.7, -s * 1.5, 0, -s * 0.5);
        ctx.bezierCurveTo(s * 0.7, -s * 1.5, s * 1.4, -s * 0.2, 0, s);
        ctx.fill();
      } else if (p.shape === "star") {
        const r = p.size * 0.85;
        ctx.beginPath();
        for (let k = 0; k < 5; k++) {
          const a1 = (k * 2 * Math.PI) / 5 - Math.PI / 2;
          const a2 = a1 + Math.PI / 5;
          ctx.lineTo(Math.cos(a1) * r, Math.sin(a1) * r);
          ctx.lineTo(Math.cos(a2) * r * 0.45, Math.sin(a2) * r * 0.45);
        }
        ctx.closePath();
        ctx.fill();
      } else {
        ctx.beginPath();
        ctx.arc(0, 0, p.size * 0.55, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    _drawBee(ctx, b, timeSec) {
      // Rainbow trail behind fed bee
      if (b.trail.length > 1) {
        for (let i = 1; i < b.trail.length; i++) {
          const prev = b.trail[i - 1];
          const cur = b.trail[i];
          const alpha = Math.max(0, Math.min(0.75, cur.life));
          ctx.strokeStyle = RAINBOW[i % RAINBOW.length];
          ctx.globalAlpha = alpha;
          ctx.lineWidth = Math.max(2, (i / b.trail.length) * 10);
          ctx.lineCap = "round";
          ctx.beginPath();
          ctx.moveTo(prev.x, prev.y);
          ctx.lineTo(cur.x, cur.y);
          ctx.stroke();
        }
        ctx.globalAlpha = 1;
      }

      ctx.save();
      ctx.translate(b.x, b.y);
      const facing = b.vx >= 0 ? 1 : -1;
      ctx.scale(facing * b.scale, b.scale);

      if (b.spinTimer > 0) {
        const spinProgress = 1 - b.spinTimer / 0.65;
        ctx.rotate(spinProgress * Math.PI * 2);
      } else {
        ctx.rotate(Math.sin(b.phase) * 0.08);
      }

      // Soft rainbow halo when happy/fed
      if (b.rainbowTimer > 0) {
        const glow = ctx.createRadialGradient(0, 0, 4, 0, 0, 28);
        glow.addColorStop(0, "rgba(255, 224, 102, 0.55)");
        glow.addColorStop(0.55, RAINBOW[Math.floor(timeSec * 8) % RAINBOW.length] + "55");
        glow.addColorStop(1, "rgba(255, 255, 255, 0)");
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(0, 0, 28, 0, Math.PI * 2);
        ctx.fill();
      }

      // Fluttering translucent wings
      const flap = Math.sin(b.wingPhase) * 0.38;
      ctx.save();
      ctx.translate(-3, -10);
      ctx.rotate(-0.4 + flap);
      ctx.fillStyle = "rgba(255, 255, 255, 0.85)";
      ctx.strokeStyle = "rgba(120, 145, 190, 0.65)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.ellipse(-4, -8, 10, 6.2, -0.35, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();

      ctx.save();
      ctx.translate(4, -10);
      ctx.rotate(0.25 - flap);
      ctx.fillStyle = "rgba(240, 250, 255, 0.88)";
      ctx.strokeStyle = "rgba(120, 145, 190, 0.65)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.ellipse(2, -7, 9, 5.5, 0.25, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();

      // Tiny stinger
      ctx.fillStyle = "#2F261A";
      ctx.beginPath();
      ctx.moveTo(-16, 1);
      ctx.lineTo(-22, 2.5);
      ctx.lineTo(-16, 4.5);
      ctx.closePath();
      ctx.fill();

      // Chubby golden body
      ctx.fillStyle = "#FFD13B";
      ctx.strokeStyle = "#3A2B16";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.ellipse(0, 1, 17, 12.5, 0, 0, Math.PI * 2);
      ctx.fill();

      // Fuzzy stripes clipped to body
      ctx.save();
      ctx.beginPath();
      ctx.ellipse(0, 1, 17, 12.5, 0, 0, Math.PI * 2);
      ctx.clip();
      ctx.fillStyle = b.rainbowTimer > 0 ? RAINBOW[Math.floor(timeSec * 6) % RAINBOW.length] : "#3A2B16";
      ctx.fillRect(-12, -13, 5.5, 28);
      ctx.fillStyle = "#3A2B16";
      ctx.fillRect(-2, -13, 5.5, 28);
      ctx.restore();

      // Re-stroke outline for crisp look
      ctx.strokeStyle = "#3A2B16";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.ellipse(0, 1, 17, 12.5, 0, 0, Math.PI * 2);
      ctx.stroke();

      // Rosy cheek
      ctx.fillStyle = "rgba(255, 118, 148, 0.65)";
      ctx.beginPath();
      ctx.ellipse(10.5, 4, 3.2, 2.2, 0, 0, Math.PI * 2);
      ctx.fill();

      // Cute eye & shine
      ctx.fillStyle = "#221A10";
      ctx.beginPath();
      ctx.arc(10.5, -1.5, 2.6, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#FFFFFF";
      ctx.beginPath();
      ctx.arc(11.3, -2.4, 1.0, 0, Math.PI * 2);
      ctx.fill();

      // Smile
      ctx.strokeStyle = "#3A2B16";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(12.2, 2.8, 2.4, 0.15 * Math.PI, 0.85 * Math.PI);
      ctx.stroke();

      // Antennae
      ctx.strokeStyle = "#3A2B16";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(9, -10);
      ctx.quadraticCurveTo(13, -17, 17, -15);
      ctx.moveTo(12, -8);
      ctx.quadraticCurveTo(18, -14, 21, -11);
      ctx.stroke();
      ctx.fillStyle = "#FF8FA3";
      ctx.beginPath();
      ctx.arc(17, -15, 2, 0, Math.PI * 2);
      ctx.arc(21, -11, 2, 0, Math.PI * 2);
      ctx.fill();

      ctx.restore();
    }

    _draw(timeSec) {
      if (!this.ctx) return;
      const ctx = this.ctx;
      ctx.clearRect(0, 0, this.width, this.height);
      for (const b of this.bees) this._drawBee(ctx, b, timeSec);
      for (const p of this.particles) this._drawParticle(ctx, p);
    }

    destroy() {
      this.running = false;
      this.targetAlpha = 0;
      if (this._badgeHideTimer) {
        clearTimeout(this._badgeHideTimer);
        this._badgeHideTimer = null;
      }
      this._finishStop();
      window.removeEventListener("resize", this._onResize);
      window.removeEventListener("pointerdown", this._onPointerDown, true);
      window.removeEventListener("click", this._onClickCapture, true);
    }
  }

  window.CutKingBees = CutKingBees;
})();
