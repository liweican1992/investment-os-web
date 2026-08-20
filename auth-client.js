/*
 * Investment OS · 浏览器端登录层
 * 创建者：李伟灿
 *
 * 该模块只负责“证明你是谁”，不负责任何业务数据：
 *   1. 向 /api/auth/config 询问服务端是否开启登录；
 *   2. 未开启时直接放行，保持单用户本机模式的原有体验；
 *   3. 开启时用 Firebase Google 登录换取 ID Token，换取服务端 Cookie；
 *   4. 后续请求自动携带 Cookie，无需每次附带 Authorization 头。
 */

const InvestmentAuth = (() => {
  const state = {
    required: false,
    ready: false,
    user: null,
    config: null,
    modelBaseUrl: "",
    onReady: null,
  };

  const gate = () => document.getElementById("auth-root");
  const shell = () => document.querySelector(".app-shell");
  const messageNode = () => document.getElementById("auth-message");
  const signInButton = () => document.getElementById("google-sign-in");

  function setMessage(text, tone = "") {
    const node = messageNode();
    if (!node) return;
    node.textContent = text;
    node.className = tone ? `auth-message ${tone}` : "auth-message";
  }

  function showGate() {
    gate()?.removeAttribute("hidden");
    shell()?.setAttribute("hidden", "");
  }

  function showApp() {
    gate()?.setAttribute("hidden", "");
    shell()?.removeAttribute("hidden");
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const node = document.createElement("script");
      node.src = src;
      node.async = false;
      node.onload = () => resolve();
      node.onerror = () => reject(new Error("登录组件加载失败"));
      document.head.appendChild(node);
    });
  }

  async function loadFirebaseSdk() {
    if (window.firebase?.auth) return;
    await loadScript("/vendor/firebase/firebase-app-compat.js");
    await loadScript("/vendor/firebase/firebase-auth-compat.js");
    if (!window.firebase?.auth) throw new Error("登录组件不可用，请刷新页面重试");
  }

  async function createCookieSession() {
    const user = window.firebase?.auth?.().currentUser;
    if (!user) return;
    const token = await user.getIdToken();
    await fetch("/api/auth/cookie", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
    });
  }

  /** 附带在需要显式鉴权的 API 请求上的认证头；Cookie 已自动附加。 */
  async function authHeaders() {
    return {};
  }

  function currentUser() {
    return state.user;
  }

  function isRequired() {
    return state.required;
  }

  function modelBaseUrl() {
    return state.modelBaseUrl;
  }

  async function signIn() {
    const button = signInButton();
    if (button) button.disabled = true;
    setMessage("正在打开 Google 登录…");
    try {
      const provider = new window.firebase.auth.GoogleAuthProvider();
      provider.setCustomParameters({ prompt: "select_account" });
      await window.firebase.auth().signInWithPopup(provider);
    } catch (error) {
      const code = error?.code || "";
      let hint = "登录失败，请检查登录方式后重试。";
      if (code === "auth/popup-closed-by-user") hint = "登录窗口已关闭，可再次点击登录。";
      if (code === "auth/popup-blocked") hint = "浏览器拦截了登录窗口，请允许弹窗后重试。";
      if (code === "auth/unauthorized-domain") hint = "当前域名未加入 Firebase 授权域名列表，请联系管理员。";
      setMessage(hint, "error");
      if (button) button.disabled = false;
    }
  }

  async function signOut() {
    if (!state.required) return;
    try {
      await fetch("/api/auth/cookie", { method: "DELETE" });
    } catch (e) { /* ignore */ }
    await window.firebase.auth().signOut();
  }

  /** 登录态失效时由 api() 回调，立即退回登录页。 */
  function handleUnauthorized() {
    if (!state.required) return;
    state.user = null;
    showGate();
    setMessage("登录状态已失效，请重新登录。", "error");
    const button = signInButton();
    if (button) button.disabled = false;
  }

  async function start(onAuthenticated) {
    state.onReady = onAuthenticated;

    let config;
    try {
      const response = await fetch("/api/auth/config", { headers: { "Content-Type": "application/json" } });
      config = await response.json();
    } catch (error) {
      showGate();
      setMessage("无法连接服务，请确认服务已启动后刷新页面。", "error");
      return;
    }

    state.required = Boolean(config.auth_required);
    state.config = config.firebase || {};
    state.modelBaseUrl = config.model_base_url || "";

    if (!state.required) {
      state.ready = true;
      showApp();
      onAuthenticated?.();
      return;
    }

    if (!state.config.apiKey || !state.config.projectId) {
      showGate();
      setMessage("服务端已开启登录，但缺少 Firebase 前端配置，请联系管理员。", "error");
      return;
    }

    try {
      const sessionResp = await fetch("/api/auth/session");
      if (sessionResp.ok) {
        const session = await sessionResp.json();
        if (session.user) {
          state.user = session.user;
          state.ready = true;
          showApp();
          onAuthenticated?.();
          return;
        }
      }
    } catch (e) { /* fall through to Firebase */ }

    showGate();
    try {
      await loadFirebaseSdk();
    } catch (error) {
      setMessage("登录组件加载失败，请刷新页面后重试。", "error");
      return;
    }

    if (!window.firebase.apps.length) window.firebase.initializeApp(state.config);
    await window.firebase.auth().setPersistence(window.firebase.auth.Auth.Persistence.LOCAL);

    const button = signInButton();
    if (button && !button.dataset.bound) {
      button.dataset.bound = "1";
      button.addEventListener("click", signIn);
    }

    window.firebase.auth().onAuthStateChanged(async (user) => {
      if (!user) {
        state.user = null;
        showGate();
        setMessage("使用公司 Google 账号登录，进入你的独立工作区。");
        if (button) button.disabled = false;
        return;
      }
      state.user = { uid: user.uid, email: user.email, name: user.displayName, picture: user.photoURL };
      state.ready = true;
      showApp();
      // 必须先等服务端种好 Cookie，再触发业务请求，否则数据请求会因缺少登录态被弹回。
      try {
        await createCookieSession();
      } catch (e) { /* 会话接口失败时由后续 401 兜底 */ }
      state.onReady?.();
    });
  }

  return { start, authHeaders, currentUser, isRequired, modelBaseUrl, signIn, signOut, handleUnauthorized };
})();

window.InvestmentAuth = InvestmentAuth;
