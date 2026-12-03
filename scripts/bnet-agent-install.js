// Ask the Battle.net Agent to install the Battle.net app, the way Blizzard's
// setup does. create-bottle.sh runs this under Wine's cscript when the setup
// stalls at 45% (issue #60).
// Usage: cscript //nologo bnet-agent-install.js <agent port> <install dir>
// Exit status: 0 installed, 1 failed, 2 the agent stopped answering (create-bottle.sh starts it again).
//
// The agent only answers clients running inside the bottle (curl from macOS
// gets 401), hence JScript + WinHttp instead of curl.
//
// On a slow Mac the agent can take a minute to answer POST /install and drops
// the waiting connection meanwhile, although it did queue the install (#256:
// M1 Air 8 GB, HTTP 201 after 59.6 s, the client saw 0x8007274C). So a request
// that got no answer is not the end: the script asks whether the install is
// there and goes on from that.
//
// The minute itself: a starting agent first checks its connection to Blizzard
// and reports state 1007 until that is done. The check took 0.4 s on an M4 and
// 60 s on that M1 Air. POST /install waits for it, the agent drops a client it
// has not heard from for 10 s, and with no client left it quits right after
// answering. So the script keeps asking GET /agent until the state moves on,
// which also keeps it a connected client, and only then queues the install.
var args = WScript.Arguments, port = args(0), dir = args(1).replace(/\\/g, "/"), token = "", lastError = "", agentState = 0;
var QUEUE = '{"instructions_patch_url":"http://us.patch.battle.net:1119/bna",' +
  '"instructions_product":"NGDP","monitor_pid":12345,' +
  '"priority":{"insert_at_head":true,"value":900},"uid":"battle.net"}';

function call(method, path, body, receiveMs) {
  var r = new ActiveXObject("WinHttp.WinHttpRequest.5.1");
  r.SetTimeouts(5000, 5000, 30000, receiveMs || 30000);   // resolve, connect, send, receive (ms)
  r.Open(method, "http://127.0.0.1:" + port + path, false);
  r.SetRequestHeader("User-Agent", "phoenix-agent/1.0");
  if (token) r.SetRequestHeader("Authorization", token);
  r.Send(body || "");
  if (r.Status < 200 || r.Status > 299) throw new Error(method + " " + path + ": HTTP " + r.Status + " " + r.ResponseText);
  return r.ResponseText;
}

// The answer, or null when the agent refused, timed out or dropped the connection (lastError says which).
function attempt(method, path, body, receiveMs) {
  try { return call(method, path, body, receiveMs); }
  catch (e) { lastError = method + " " + path + ": " + e.message; return null; }
}

function signIn() {
  var answer = attempt("GET", "/agent") || "";
  var auth = /"authorization"\s*:\s*"([^"]+)"/.exec(answer), state = /"state"\s*:\s*(\d+)/.exec(answer);
  if (auth) { token = auth[1]; agentState = state ? parseInt(state[1], 10) : 0; }
  return !!auth;
}

function gone(what) {
  var e = new Error("the agent stopped answering " + what + " (" + lastError + ")");
  e.agentGone = true;
  return e;
}

function main() {
  var i, state;
  for (i = 0; i < 30 && !signIn(); i++) WScript.Sleep(2000);
  if (!token) throw gone("at the start");

  // Up to five minutes for the agent to finish starting (state 1007), asking every 2 s.
  var silent = 0;
  for (i = 0; agentState === 1007 && i < 150; i++) {
    if (i === 5) WScript.Echo("    The agent is still starting (its connection check to Blizzard is slow here); waiting for it");
    WScript.Sleep(2000);
    if (signIn()) silent = 0;
    else if (++silent > 15) throw gone("while it was starting");
  }

  // Queue the install. No answer within two minutes still leaves three more to see it appear.
  if (attempt("GET", "/install/battle.net") === null && attempt("POST", "/install", QUEUE, 120000) === null) {
    WScript.Echo("    The agent is slow to take the install; waiting for it");
    for (i = 1; attempt("GET", "/install/battle.net") === null; i++) {
      if (i > 90) throw gone("before it queued the install");
      if (i % 30 === 0) { signIn(); attempt("POST", "/install", QUEUE, 120000); }
      WScript.Sleep(2000);
    }
  }

  var options = '{"account_country":"USA","finalized":true,"game_dir":"' + dir + '",' +
    '"geo_ip_country":"US","language":["enus"],"selected_asset_locale":"enus",' +
    '"selected_locale":"enus","shortcut":"all","tome_torrent":""}';
  for (i = 0; attempt("POST", "/install/battle.net", options, 120000) === null; i++) {
    if (i >= 10) throw gone("when given the install folder");
    WScript.Sleep(3000);
  }

  silent = 0;
  for (i = 0; i < 450; i++) {   // 15 minutes
    state = attempt("GET", "/install/battle.net");
    if (state === null) {
      if (++silent > 30) throw gone("during the download");   // a minute without one answer
      if (silent % 5 === 0) signIn();
    } else {
      silent = 0;
      if (/"download_complete"\s*:\s*true/.test(state)) return 0;
      var progress = /"progress"\s*:\s*([0-9.]+)/.exec(state);
      if (progress && parseFloat(progress[1]) >= 1) return 0;
    }
    WScript.Sleep(2000);
  }
  throw new Error("the install did not finish in 15 minutes");
}

try {
  WScript.Quit(main());
} catch (e) {
  WScript.Echo("    Agent install: " + e.message);
  WScript.Quit(e.agentGone ? 2 : 1);
}
