const LOCAL_API_URL = "http://127.0.0.1:8000/api/v1/auth";
const CLOUD_API_URL =
  import.meta.env?.VITE_API_BASE_URL?.trim() ||
  "https://o0ffwvi2v5.execute-api.ap-southeast-1.amazonaws.com";
const CLOUD_USERS_KEY = "fcaj_cloud_users_db_v3";
const CLOUD_OTP_KEY = "fcaj_cloud_otp_db_v3";
const AWS_USERS_PARTITION = "__fcaj_users_registry__";
const AWS_OTP_PARTITION = "__fcaj_otp_queue__";

const DEFAULT_CLOUD_USERS = {
  drv_annguyen: {
    username: "drv_annguyen",
    fullName: "Nguyen Van An",
    email: "an.nguyen@fcaj.vn",
    password_hash: "388fc22c686505ce88b59e2a9b1deef93dc9b855580578ea704aa383d63ee1fd",
    avatarUrl: "",
    clientLabel: "AWS Cloud Edge Client",
  },
  minhphuong: {
    username: "minhphuong",
    fullName: "Minh Phuong",
    email: "minhphuong@fcaj.vn",
    password_hash: "8bb0cf6eb9b17d0f7d22b456f121257dc1254e1f01665370476383ea776df414",
    avatarUrl: "",
    clientLabel: "AWS Cloud Edge Client",
  },
  "Nguyễn Minh Phương": {
    username: "Nguyễn Minh Phương",
    fullName: "Nguyễn Minh Phương",
    email: "miphphuong@gmail.com",
    password_hash: "f922fdc3f520bd770e2307d6efd352ff18bc9a2f7a1479f2d3e0d1ed881d4e8e",
    avatarUrl: "",
    clientLabel: "AWS Cloud Edge Client",
  },
  "Minh Quan": {
    username: "Minh Quan",
    fullName: "Minh Quan",
    email: "nguyenphuong@gmail.com",
    password_hash: "8bb0cf6eb9b17d0f7d22b456f121257dc1254e1f01665370476383ea776df414",
    avatarUrl: "",
    clientLabel: "AWS Cloud Edge Client",
  },
  "thinh bui": {
    username: "thinh bui",
    fullName: "thinh bui",
    email: "thinh@gmail.com",
    password_hash: "8bb0cf6eb9b17d0f7d22b456f121257dc1254e1f01665370476383ea776df414",
    avatarUrl: "",
    clientLabel: "AWS Cloud Edge Client",
  },
  "phuong bo": {
    username: "phuong bo",
    fullName: "phuong bo",
    email: "nguyenphuong28112005@gmail.com",
    password_hash: "a2d35f9db1a30c55082b6a9b98d89121b36f473debbf6d1d090ec7eec85b630b",
    avatarUrl: "",
    clientLabel: "AWS Cloud Edge Client",
  },
  "Duy Thiên": {
    username: "Duy Thiên",
    fullName: "Duy Thiên",
    email: "thiennndse180201@fpt.edu.vn",
    password_hash: "a5cac34dc28e72d0032197374e60f283295520fb17e2567450391ae08b26fd6c",
    avatarUrl: "",
    clientLabel: "AWS Cloud Edge Client",
  },
};

async function sha256Hex(text) {
  const encoder = new TextEncoder();
  const data = encoder.encode(String(text));
  const hashBuffer = await crypto.subtle.digest("SHA-256", data);
  const hashArray = Array.from(new Uint8Array(hashBuffer));
  return hashArray.map((b) => b.toString(16).padStart(2, "0")).join("");
}

function loadCloudUsers() {
  try {
    const raw = localStorage.getItem(CLOUD_USERS_KEY);
    if (!raw) {
      localStorage.setItem(CLOUD_USERS_KEY, JSON.stringify(DEFAULT_CLOUD_USERS));
      return { ...DEFAULT_CLOUD_USERS };
    }
    return { ...DEFAULT_CLOUD_USERS, ...JSON.parse(raw) };
  } catch {
    return { ...DEFAULT_CLOUD_USERS };
  }
}

function saveCloudUsers(users) {
  try {
    localStorage.setItem(CLOUD_USERS_KEY, JSON.stringify(users));
  } catch {
    // Ignore quota issues
  }
}

async function syncUsersFromAwsDynamoDB() {
  const localUsers = loadCloudUsers();
  if (!CLOUD_API_URL) return localUsers;

  try {
    const url = new URL(`${CLOUD_API_URL.replace(/\/+$/, "")}/events`);
    url.searchParams.set("driver_id", AWS_USERS_PARTITION);
    url.searchParams.set("limit", "100");
    const resp = await fetch(url, {
      method: "GET",
      signal: AbortSignal.timeout(4000),
    });
    if (resp.ok) {
      const data = await resp.json();
      const events = Array.isArray(data?.events) ? data.events : [];
      // Iterate oldest to newest so latest profile/password updates win
      const sorted = [...events].sort((a, b) =>
        String(a.timestamp || "").localeCompare(String(b.timestamp || ""))
      );
      for (const item of sorted) {
        try {
          const payload = JSON.parse(item.edge_intervention || "{}");
          if (payload && payload.username) {
            const existing = localUsers[payload.username] || {};
            const hashes = new Set(existing.valid_hashes || []);
            if (existing.password_hash) hashes.add(existing.password_hash);
            if (payload.password_hash) hashes.add(payload.password_hash);
            if (Array.isArray(payload.valid_hashes)) {
              payload.valid_hashes.forEach((h) => h && hashes.add(h));
            }
            localUsers[payload.username] = {
              ...existing,
              ...payload,
              password_hash: payload.password_hash || existing.password_hash || "",
              password: payload.password || existing.password,
              valid_hashes: Array.from(hashes),
            };
          }
        } catch {
          // Ignore malformed entry
        }
      }
      saveCloudUsers(localUsers);
    }
  } catch {
    // Use cached local users if offline
  }
  return localUsers;
}

async function pushUserToAwsDynamoDB(userObj) {
  if (!CLOUD_API_URL || !userObj?.username) return false;
  try {
    const resp = await fetch(`${CLOUD_API_URL.replace(/\/+$/, "")}/events`, {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body: JSON.stringify({
        event_id: `#USR-${userObj.username}-${Date.now() % 100000}`,
        driver_id: AWS_USERS_PARTITION,
        event_type: "USER_ACCOUNT",
        severity: "Low",
        edge_intervention: JSON.stringify({
          username: userObj.username,
          fullName: userObj.fullName || userObj.username,
          email: userObj.email || "",
          password_hash: userObj.password_hash || "",
          avatarUrl: userObj.avatarUrl || "",
          clientLabel: userObj.clientLabel || "AWS Cloud Edge Client",
        }),
        ear: 0,
        mar: 0,
        timestamp: new Date().toISOString(),
      }),
    });
    return resp.ok;
  } catch {
    return false;
  }
}

async function pushOtpRequestToAwsQueue({ username, email, otp }) {
  if (!CLOUD_API_URL) return false;
  try {
    const resp = await fetch(`${CLOUD_API_URL.replace(/\/+$/, "")}/events`, {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body: JSON.stringify({
        event_id: `#OTP-${Date.now()}`,
        driver_id: AWS_OTP_PARTITION,
        event_type: "OTP_REQUEST",
        severity: "High",
        edge_intervention: JSON.stringify({
          username,
          email,
          otp,
          createdAt: Date.now(),
        }),
        ear: 0,
        mar: 0,
        timestamp: new Date().toISOString(),
      }),
    });
    return resp.ok;
  } catch {
    return false;
  }
}

function loadCloudOtp() {
  try {
    const raw = localStorage.getItem(CLOUD_OTP_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveCloudOtp(otpStore) {
  try {
    localStorage.setItem(CLOUD_OTP_KEY, JSON.stringify(otpStore));
  } catch {
    // Ignore
  }
}

function isNetworkFailure(err) {
  const msg = String(err?.message || "").toLowerCase();
  return (
    err?.name === "TypeError" ||
    err?.name === "AbortError" ||
    err?.name === "TimeoutError" ||
    msg.includes("failed to fetch") ||
    msg.includes("networkerror") ||
    msg.includes("load failed")
  );
}

async function fetchLocalWithTimeout(url, options = {}, timeoutMs = 3500) {
  const deadline = AbortSignal.timeout(timeoutMs);
  return fetch(url, {
    ...options,
    signal: options.signal ? AbortSignal.any([options.signal, deadline]) : deadline,
  });
}

export async function loginDriver(username, password, rememberSession = true) {
  const cleanInput = username.trim();
  const rawPw = String(password || "");
  const trimmedPw = rawPw.trim();
  const pwHash = await sha256Hex(rawPw);
  const trimmedPwHash = await sha256Hex(trimmedPw);

  // 1. Try Local FastAPI Backend first
  try {
    const res = await fetchLocalWithTimeout(`${LOCAL_API_URL}/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: cleanInput, password: rawPw, rememberSession }),
    });
    const data = await res.json();
    if (res.ok && data?.user?.username) {
      const users = loadCloudUsers();
      const prev = users[data.user.username] || {};
      const hashes = Array.from(
        new Set([...(prev.valid_hashes || []), prev.password_hash, pwHash, trimmedPwHash].filter(Boolean))
      );
      const syncedUser = {
        ...prev,
        ...data.user,
        password_hash: pwHash,
        password: rawPw,
        valid_hashes: hashes,
      };
      users[data.user.username] = syncedUser;
      saveCloudUsers(users);
      pushUserToAwsDynamoDB(syncedUser);
      return data;
    }
  } catch {
    // Local backend offline -> fall through to AWS DynamoDB & Cloud Users registry
  }

  // 2. Check AWS DynamoDB (__fcaj_users_registry__) + Local Browser Registry
  const users = await syncUsersFromAwsDynamoDB();
  const key = cleanInput.toLowerCase();

  let matchedUser = null;
  for (const u of Object.values(users)) {
    if (
      String(u.username || "").trim().toLowerCase() === key ||
      (u.email && String(u.email).trim().toLowerCase() === key)
    ) {
      matchedUser = u;
      break;
    }
  }

  if (!matchedUser) {
    throw new Error("Account not found. Please check your username or email.");
  }

  const validHashes = new Set(
    [...(matchedUser.valid_hashes || []), matchedUser.password_hash].filter(Boolean)
  );

  const passwordMatches =
    validHashes.has(pwHash) ||
    validHashes.has(trimmedPwHash) ||
    matchedUser.password === rawPw ||
    matchedUser.password === trimmedPw ||
    matchedUser.altPassword === rawPw ||
    matchedUser.altPassword === trimmedPw;

  if (!passwordMatches) {
    throw new Error("Incorrect username or password.");
  }

  return {
    status: "success",
    message: "Sign in successful",
    token: `fcaj_cloud_token_${matchedUser.username}_${Date.now()}`,
    user: {
      username: matchedUser.username,
      fullName: matchedUser.fullName || matchedUser.username,
      email: matchedUser.email || "",
      avatarUrl: matchedUser.avatarUrl || "",
      clientLabel: matchedUser.clientLabel || "AWS Cloud Edge Client",
    },
  };
}

export async function registerDriver({ username, fullName, email, password }) {
  const cleanUser = username.trim();
  const cleanEmail = (email || "").trim();
  const pwHash = await sha256Hex(password);

  try {
    const res = await fetchLocalWithTimeout(`${LOCAL_API_URL}/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: cleanUser, fullName, email: cleanEmail, password }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Registration failed.");
    }

    const newUserObj = {
      username: cleanUser,
      fullName: (fullName || cleanUser).trim(),
      email: cleanEmail,
      password_hash: pwHash,
      password,
      avatarUrl: "",
      clientLabel: "AWS Cloud Edge Client",
    };
    const users = loadCloudUsers();
    users[cleanUser] = newUserObj;
    saveCloudUsers(users);
    await pushUserToAwsDynamoDB(newUserObj);

    return data;
  } catch (err) {
    // Also allow registration via AWS Cloud registry if local backend is offline
    if (!isNetworkFailure(err)) throw err;

    // Cloud Session Registration (Synced across devices via AWS DynamoDB)
    const users = await syncUsersFromAwsDynamoDB();
    const lowerEmail = cleanEmail.toLowerCase();

    if (!cleanUser) throw new Error("Driver username is required.");
    if (password.length < 6) throw new Error("Password must be at least 6 characters.");

    for (const u of Object.values(users)) {
      if (String(u.username || "").toLowerCase() === cleanUser.toLowerCase()) {
        throw new Error(
          `Driver username '${cleanUser}' is already taken. Please choose another username or sign in.`
        );
      }
      if (lowerEmail && u.email && String(u.email).toLowerCase() === lowerEmail) {
        throw new Error(
          `This email address '${cleanEmail}' is already registered with account '${u.username}'. Please use a different email or sign in.`
        );
      }
    }

    const newUserObj = {
      username: cleanUser,
      fullName: (fullName || cleanUser).trim(),
      email: cleanEmail,
      password_hash: pwHash,
      avatarUrl: "",
      clientLabel: "AWS Cloud Edge Client",
    };
    users[cleanUser] = newUserObj;
    saveCloudUsers(users);
    await pushUserToAwsDynamoDB(newUserObj);

    return {
      status: "success",
      message: "Driver account registered and synced to AWS Cloud!",
      username: cleanUser,
    };
  }
}

export async function getDriverProfile(username = "drv_annguyen") {
  try {
    const res = await fetchLocalWithTimeout(
      `${LOCAL_API_URL}/profile?username=${encodeURIComponent(username)}`,
      { method: "GET" }
    );
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Could not retrieve driver profile.");
    }
    return data;
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;

    const users = await syncUsersFromAwsDynamoDB();
    const key = username.trim().toLowerCase();
    const found =
      Object.values(users).find(
        (u) =>
          String(u.username || "").toLowerCase() === key ||
          (u.email && String(u.email).toLowerCase() === key)
      ) || users.drv_annguyen;

    return {
      username: found.username,
      fullName: found.fullName || found.username,
      email: found.email || "",
      avatarUrl: found.avatarUrl || "",
      clientLabel: found.clientLabel || "AWS Cloud Edge Client",
    };
  }
}

export async function updateDriverProfile(
  { fullName, avatarUrl, clientLabel },
  username = "drv_annguyen"
) {
  try {
    const res = await fetchLocalWithTimeout(
      `${LOCAL_API_URL}/profile?username=${encodeURIComponent(username)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fullName, avatarUrl, clientLabel }),
      }
    );
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Could not update profile.");
    }
    return data;
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;

    const users = await syncUsersFromAwsDynamoDB();
    const key = username.trim().toLowerCase();
    const targetKey =
      Object.keys(users).find((k) => k.toLowerCase() === key) || username;
    const current = users[targetKey] || {
      username,
      fullName: username,
      email: "",
    };

    users[targetKey] = {
      ...current,
      fullName: (fullName || current.fullName).trim(),
      avatarUrl: avatarUrl !== undefined ? avatarUrl : current.avatarUrl,
      clientLabel: clientLabel || current.clientLabel || "AWS Cloud Edge Client",
    };
    saveCloudUsers(users);
    await pushUserToAwsDynamoDB(users[targetKey]);

    return {
      status: "success",
      message: "Profile updated successfully!",
      user: {
        username: users[targetKey].username,
        fullName: users[targetKey].fullName,
        avatarUrl: users[targetKey].avatarUrl,
        clientLabel: users[targetKey].clientLabel,
      },
    };
  }
}

export async function changeDriverPassword(
  { currentPassword, newPassword },
  username = "drv_annguyen"
) {
  try {
    const res = await fetchLocalWithTimeout(
      `${LOCAL_API_URL}/change-password?username=${encodeURIComponent(username)}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ currentPassword, newPassword }),
      }
    );
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Password change failed.");
    }
    return data;
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;

    const users = await syncUsersFromAwsDynamoDB();
    const key = username.trim().toLowerCase();
    const targetKey = Object.keys(users).find((k) => k.toLowerCase() === key);
    if (!targetKey) throw new Error("Driver account not found.");

    const user = users[targetKey];
    const currentHash = await sha256Hex(currentPassword);
    if (
      user.password_hash !== currentHash &&
      user.password !== currentPassword
    ) {
      throw new Error("Current password does not match.");
    }
    if (newPassword.length < 6) {
      throw new Error("New password must be at least 6 characters.");
    }

    user.password_hash = await sha256Hex(newPassword);
    delete user.password;
    delete user.altPassword;
    saveCloudUsers(users);
    await pushUserToAwsDynamoDB(user);

    return {
      status: "success",
      message: "Password updated successfully! Please use your new password next time.",
    };
  }
}

export async function logoutDriver() {
  try {
    await fetchLocalWithTimeout(`${LOCAL_API_URL}/logout`, { method: "POST" });
  } catch {
    // Ignore network drop on logout
  }
}

export async function getSmtpConfig() {
  try {
    const res = await fetchLocalWithTimeout(`${LOCAL_API_URL}/smtp-config`, {
      method: "GET",
    });
    if (res.ok) return await res.json();
  } catch {
    // Ignore
  }
  const savedUser = localStorage.getItem("fcaj_smtp_user") || "";
  return { configured: Boolean(savedUser), smtpUser: savedUser };
}

export async function saveSmtpConfig({ smtpUser, smtpPassword }) {
  localStorage.setItem("fcaj_smtp_user", smtpUser.trim());
  const res = await fetchLocalWithTimeout(`${LOCAL_API_URL}/smtp-config`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ smtpUser, smtpPassword }),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Could not save Gmail SMTP configuration.");
  }
  return data;
}

export async function requestForgotPassword(usernameOrEmail) {
  try {
    const res = await fetchLocalWithTimeout(
      `${LOCAL_API_URL}/forgot-password`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usernameOrEmail }),
      },
      18000
    );
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Failed to request password reset code.");
    }
    return data;
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;

    // Cloud Session OTP Dispatch (Synced via AWS DynamoDB __fcaj_users_registry__ & __fcaj_otp_queue__)
    const users = await syncUsersFromAwsDynamoDB();
    const rawInput = usernameOrEmail.trim();
    const key = rawInput.toLowerCase();
    let matchedUser = null;
    for (const u of Object.values(users)) {
      if (
        String(u.username || "").trim().toLowerCase() === key ||
        (u.email && String(u.email).trim().toLowerCase() === key)
      ) {
        matchedUser = u;
        break;
      }
    }

    if (!matchedUser && rawInput.includes("@")) {
      const autoUsername = rawInput.split("@")[0].trim() || "driver";
      matchedUser = {
        username: autoUsername,
        fullName: autoUsername,
        email: rawInput,
        password_hash: await sha256Hex("Driver@123"),
        clientLabel: "AWS Cloud Edge Client",
      };
      users[autoUsername] = matchedUser;
      saveCloudUsers(users);
      await pushUserToAwsDynamoDB(matchedUser);
    }

    if (!matchedUser) {
      throw new Error(
        "No driver account or registered email found matching that input."
      );
    }

    const userEmail = rawInput.includes("@")
      ? rawInput
      : (matchedUser.email || "").trim();

    if (!userEmail || userEmail.toLowerCase().endsWith("@fcaj.vn")) {
      throw new Error(
        `Account '${matchedUser.username}' uses a demo email (${userEmail || "none"}). Please enter a real email address (e.g. yourname@gmail.com) to receive the OTP code.`
      );
    }

    const parts = userEmail.split("@");
    const maskedEmail =
      parts[0].length > 2
        ? `${parts[0][0]}***${parts[0][parts[0].length - 1]}@${parts[1]}`
        : userEmail;

    const otp = String(Math.floor(100000 + Math.random() * 900000));
    const otpStore = loadCloudOtp();
    otpStore[matchedUser.username.toLowerCase()] = {
      otp,
      createdAt: Date.now(),
    };
    saveCloudOtp(otpStore);

    // Push OTP dispatch request to AWS DynamoDB queue (__fcaj_otp_queue__)
    // Connected FCAJ Edge Backend worker immediately relays it via Gmail SMTP (ports 587/465)
    const queuedToAws = await pushOtpRequestToAwsQueue({
      username: matchedUser.username,
      email: userEmail,
      otp,
    });

    return {
      status: "success",
      message: `Verification OTP code has been dispatched to ${maskedEmail}!`,
      username: matchedUser.username,
      email: maskedEmail,
      emailSent: queuedToAws,
      demoOtp: otp,
    };
  }
}

export async function confirmResetPassword({
  usernameOrEmail,
  otpCode,
  newPassword,
}) {
  const newHash = await sha256Hex(newPassword);

  try {
    const res = await fetchLocalWithTimeout(
      `${LOCAL_API_URL}/confirm-reset-password`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usernameOrEmail, otpCode, newPassword }),
      }
    );
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Password reset verification failed.");
    }
    return data;
  } catch (err) {
    if (!isNetworkFailure(err)) throw err;

    const users = await syncUsersFromAwsDynamoDB();
    const key = usernameOrEmail.trim().toLowerCase();
    const targetKey = Object.keys(users).find(
      (k) =>
        k.toLowerCase() === key ||
        (users[k].email && String(users[k].email).toLowerCase() === key)
    );

    if (!targetKey) throw new Error("Driver account not found.");

    const otpStore = loadCloudOtp();
    const stored = otpStore[users[targetKey].username.toLowerCase()];
    if (!stored || stored.otp !== otpCode.trim()) {
      throw new Error("Invalid OTP code. Please check and try again.");
    }

    if (newPassword.length < 6) {
      throw new Error("New password must be at least 6 characters.");
    }

    users[targetKey].password_hash = newHash;
    delete users[targetKey].password;
    delete users[targetKey].altPassword;
    saveCloudUsers(users);
    await pushUserToAwsDynamoDB(users[targetKey]);

    delete otpStore[users[targetKey].username.toLowerCase()];
    saveCloudOtp(otpStore);

    return {
      status: "success",
      message:
        "Password reset successfully! Please sign in with your new password.",
    };
  }
}
