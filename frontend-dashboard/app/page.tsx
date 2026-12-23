"use client";

import React, { useState, useEffect, useRef } from "react";
import { Room, RoomEvent } from "livekit-client";
import {
  PhoneCall,
  PhoneOff,
  CalendarCheck,
  Users,
  Upload,
  CheckCircle2,
  Clock,
  Activity,
  FileText,
  Sparkles,
  RefreshCw,
  Brain,
  Eye,
  X,
  Volume2,
  Download,
  Mic,
  MapPin,
  BellRing,
  Radio,
} from "lucide-react";

const API_BASE = "http://127.0.0.1:8000";




interface Stats {
  total_calls: number;
  completed_calls: number;
  queued_calls: number;
  total_meetings: number;
  positive_sentiment: number;
}

interface CallLog {
  id: number;
  room_name: string;
  contact_name: string;
  phone_number: string;
  direction: string;
  status: string;
  transcript: string;
  ai_summary: string;
  sentiment: string;
  recording_file: string;
  created_at: string;
}

interface SHGMeeting {
  id: number;
  booking_code: string;
  contact_name: string;
  phone_number: string;
  village_name: string;
  shg_group_name: string;
  preferred_date: string;
  preferred_time: string;
  participants_count: string;
  status: string;
}

interface ActiveRoom {
  name: string;
  num_participants: number;
}

export default function NexoraCommandCenter() {
  const [activeTab, setActiveTab] = useState<"overview" | "meetings" | "calls" | "brain">("overview");
  const [stats, setStats] = useState<Stats>({
    total_calls: 0,
    completed_calls: 0,
    queued_calls: 0,
    total_meetings: 0,
    positive_sentiment: 0,
  });
  const [calls, setCalls] = useState<CallLog[]>([]);
  const [meetings, setMeetings] = useState<SHGMeeting[]>([]);
  const [activeRooms, setActiveRooms] = useState<ActiveRoom[]>([]);
  const [routeUrl, setRouteUrl] = useState<string>("");
  const [loading, setLoading] = useState(false);

  // Live In-Dashboard WebRTC Call State
  const [inLiveCall, setInLiveCall] = useState(false);
  const [connectingCall, setConnectingCall] = useState(false);
  const roomRef = useRef<Room | null>(null);
  const audioContainerRef = useRef<HTMLDivElement | null>(null);

  // Voice Settings State
  const [voiceGender, setVoiceGender] = useState<"male" | "female">("male");
  const [customVoiceId, setCustomVoiceId] = useState("");
  const [activeVoiceLabel, setActiveVoiceLabel] = useState("Male (Himanshu)");

  // Forms & Modals
  const [contactName, setContactName] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [villageName, setVillageName] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [docFile, setDocFile] = useState<File | null>(null);
  const [customPrompt, setCustomPrompt] = useState("");
  const [selectedCall, setSelectedCall] = useState<CallLog | null>(null);

  const fetchDashboardData = async () => {
    setLoading(true);
    try {
      const [statsRes, callsRes, meetingsRes, promptRes, voiceRes, roomsRes, routeRes] = await Promise.all([
        fetch(`${API_BASE}/api/stats`),
        fetch(`${API_BASE}/api/calls`),
        fetch(`${API_BASE}/api/meetings`),
        fetch(`${API_BASE}/api/config/prompt`),
        fetch(`${API_BASE}/api/config/voice`),
        fetch(`${API_BASE}/api/livekit/active-rooms`),
        fetch(`${API_BASE}/api/field-route`),
      ]);
      if (statsRes.ok) setStats(await statsRes.json());
      if (callsRes.ok) setCalls(await callsRes.json());
      if (meetingsRes.ok) setMeetings(await meetingsRes.json());
      if (roomsRes.ok) setActiveRooms(await roomsRes.json());
      if (routeRes.ok) {
        const rData = await routeRes.json();
        setRouteUrl(rData.url || "");
      }
      if (promptRes.ok) {
        const pData = await promptRes.json();
        if (pData.prompt && !customPrompt) setCustomPrompt(pData.prompt);
      }
      if (voiceRes.ok) {
        const vData = await voiceRes.json();
        if (vData.gender) setVoiceGender(vData.gender);
        if (vData.label) setActiveVoiceLabel(vData.label);
      }
    } catch (err) {
      console.error("Backend API not reachable:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDashboardData();
    const interval = setInterval(fetchDashboardData, 10000);
    return () => clearInterval(interval);
  }, []);

  const startLiveBrowserCall = async () => {
    setConnectingCall(true);
    setStatusMsg("Connecting live audio session with AI Agent...");
    try {
      const res = await fetch(`${API_BASE}/api/livekit/test-token`);
      const data = await res.json();
      if (!res.ok) throw new Error("Token fetch failed");

      const room = new Room();
      roomRef.current = room;

      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === "audio" && audioContainerRef.current) {
          const el = track.attach();
          audioContainerRef.current.appendChild(el);
        }
      });

      room.on(RoomEvent.Disconnected, () => {
        setInLiveCall(false);
        setStatusMsg("Live test call ended. Transcript & summary saving...");
        setTimeout(fetchDashboardData, 3000);
      });

      await room.connect(data.url, data.token);
      await room.localParticipant.setMicrophoneEnabled(true);
      setInLiveCall(true);
      setStatusMsg(`Connected to ${activeVoiceLabel}! Speak now...`);
    } catch {
      setStatusMsg("Live call failed. Check if voice-agent and backend-api are running.");
    } finally {
      setConnectingCall(false);
    }
  };

  const endLiveBrowserCall = async () => {
    if (roomRef.current) {
      await roomRef.current.disconnect();
      roomRef.current = null;
    }
    setInLiveCall(false);
  };

  const forceDisconnectRoom = async (roomName: string) => {
    try {
      const res = await fetch(`${API_BASE}/api/livekit/end-room/${roomName}`, { method: "POST" });
      if (res.ok) {
        setStatusMsg(`Disconnected active call: ${roomName}`);
        fetchDashboardData();
      }
    } catch {
      setStatusMsg("Failed to disconnect room.");
    }
  };

  const triggerManualReminder = async (meetingId: number) => {
    try {
      const res = await fetch(`${API_BASE}/api/meetings/${meetingId}/remind`, { method: "POST" });
      const data = await res.json();
      if (res.ok) setStatusMsg(data.message);
    } catch {
      setStatusMsg("Failed to send reminder.");
    }
  };

  const handleVoiceChange = async (selectedGender: "male" | "female") => {
    setVoiceGender(selectedGender);
    try {
      const res = await fetch(`${API_BASE}/api/config/voice`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          gender: selectedGender,
          custom_voice_id: customVoiceId,
        }),
      });
      const data = await res.json();
      if (res.ok) {
        setStatusMsg(data.message);
        if (data.config?.label) setActiveVoiceLabel(data.config.label);
      }
    } catch {
      setStatusMsg("Voice update failed.");
    }
  };

  const handleSingleCall = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!contactName || !phoneNumber) return;
    setStatusMsg("Dispatching AI Agent...");
    try {
      const res = await fetch(`${API_BASE}/api/calls/outbound`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contact_name: contactName,
          phone_number: phoneNumber,
          village_name: villageName,
        }),
      });
      const data = await res.json();
      if (res.ok) {
        setStatusMsg(`Call Dispatched! Room: ${data.room_name}`);
        setContactName("");
        setPhoneNumber("");
        setVillageName("");
        fetchDashboardData();
      }
    } catch {
      setStatusMsg("Backend API offline.");
    }
  };

  const handleCsvUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!csvFile) return;
    const formData = new FormData();
    formData.append("file", csvFile);
    setStatusMsg("Uploading CSV campaign...");
    try {
      const res = await fetch(`${API_BASE}/api/calls/bulk-csv`, { method: "POST", body: formData });
      const data = await res.json();
      if (res.ok) {
        setStatusMsg(data.message);
        setCsvFile(null);
        fetchDashboardData();
      }
    } catch {
      setStatusMsg("CSV upload failed.");
    }
  };

  const handleDocUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!docFile) return;
    const formData = new FormData();
    formData.append("file", docFile);
    setStatusMsg("Uploading knowledge document...");
    try {
      const res = await fetch(`${API_BASE}/api/knowledge/upload`, { method: "POST", body: formData });
      const data = await res.json();
      if (res.ok) {
        setStatusMsg(data.message);
        setDocFile(null);
      }
    } catch {
      setStatusMsg("Document upload failed.");
    }
  };

  const handleSavePrompt = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await fetch(`${API_BASE}/api/config/prompt`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: customPrompt }),
      });
      const data = await res.json();
      if (res.ok) setStatusMsg(data.message);
    } catch {
      setStatusMsg("Failed to save prompt.");
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 font-sans">
      <div ref={audioContainerRef} className="hidden" />

      {/* Top Navbar */}
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur sticky top-0 z-10">
        <div className="max-w-7xl mx-auto px-6 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-indigo-600 flex items-center justify-center font-bold text-lg">
              N
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight">NEXORA AI Command Center</h1>
              <p className="text-xs text-slate-400">
                Active Voice: <span className="text-indigo-400 font-medium">{activeVoiceLabel}</span>
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {!inLiveCall ? (
              <button
                onClick={startLiveBrowserCall}
                disabled={connectingCall}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold transition"
              >
                <Mic className="h-4 w-4" />
                {connectingCall ? "Connecting..." : "Test Live Call"}
              </button>
            ) : (
              <button
                onClick={endLiveBrowserCall}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-semibold animate-pulse"
              >
                <PhoneOff className="h-4 w-4" />
                End Live Call
              </button>
            )}

            <div className="hidden md:flex items-center bg-slate-950 border border-slate-800 rounded-xl p-1 text-xs">
              <button
                onClick={() => handleVoiceChange("male")}
                className={`px-3 py-1.5 rounded-lg font-medium transition ${
                  voiceGender === "male" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
                }`}
              >
                Male
              </button>
              <button
                onClick={() => handleVoiceChange("female")}
                className={`px-3 py-1.5 rounded-lg font-medium transition ${
                  voiceGender === "female" ? "bg-pink-600 text-white" : "text-slate-400 hover:text-white"
                }`}
              >
                Female
              </button>
            </div>

            <button
              onClick={fetchDashboardData}
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition"
              title="Refresh Data"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-8 space-y-8">
        {/* Live Active Calls Banner (If any call is currently active) */}
        {activeRooms.length > 0 && (
          <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <Radio className="h-5 w-5 text-emerald-400 animate-ping" />
              <div>
                <p className="text-sm font-semibold text-emerald-300">
                  {activeRooms.length} Live Call Active Right Now
                </p>
                <p className="text-xs text-slate-400">
                  Rooms: {activeRooms.map((r) => `${r.name} (${r.num_participants} participants)`).join(", ")}
                </p>
              </div>
            </div>
            <div className="flex gap-2">
              {activeRooms.map((r) => (
                <button
                  key={r.name}
                  onClick={() => forceDisconnectRoom(r.name)}
                  className="px-3 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-medium"
                >
                  End {r.name}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Top KPI Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
            <div className="flex items-center justify-between text-slate-400 text-xs">
              <span>Total Calls</span>
              <PhoneCall className="h-4 w-4 text-indigo-400" />
            </div>
            <p className="text-2xl font-bold mt-2">{stats.total_calls}</p>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
            <div className="flex items-center justify-between text-slate-400 text-xs">
              <span>Auto-Dial Queue</span>
              <Clock className="h-4 w-4 text-amber-400" />
            </div>
            <p className="text-2xl font-bold mt-2 text-amber-400">{stats.queued_calls}</p>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
            <div className="flex items-center justify-between text-slate-400 text-xs">
              <span>SHG Meetings</span>
              <CalendarCheck className="h-4 w-4 text-emerald-400" />
            </div>
            <p className="text-2xl font-bold mt-2 text-emerald-400">{stats.total_meetings}</p>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
            <div className="flex items-center justify-between text-slate-400 text-xs">
              <span>Completed</span>
              <CheckCircle2 className="h-4 w-4 text-sky-400" />
            </div>
            <p className="text-2xl font-bold mt-2">{stats.completed_calls}</p>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
            <div className="flex items-center justify-between text-slate-400 text-xs">
              <span>Positive Leads</span>
              <Sparkles className="h-4 w-4 text-pink-400" />
            </div>
            <p className="text-2xl font-bold mt-2">{stats.positive_sentiment}</p>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
          {[
            { id: "overview", label: "Dialer & Auto-Queue", icon: Activity },
            { id: "meetings", label: `Booked SHG Meetings (${meetings.length})`, icon: Users },
            { id: "calls", label: `Call Logs & Transcripts (${calls.length})`, icon: FileText },
            { id: "brain", label: "Voice, Prompt & Knowledge Base", icon: Brain },
          ].map((tab) => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id as "overview" | "meetings" | "calls" | "brain")}
                className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium transition ${
                  activeTab === tab.id
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-900 text-slate-400 hover:text-white"
                }`}
              >
                <Icon className="h-4 w-4" />
                {tab.label}
              </button>
            );
          })}
        </div>

        {statusMsg && (
          <div className="p-4 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-indigo-300 text-sm flex justify-between items-center">
            <span>{statusMsg}</span>
            <button onClick={() => setStatusMsg("")} className="text-xs underline">Dismiss</button>
          </div>
        )}

        {/* TAB 1: DIALER & CAMPAIGNS */}
        {activeTab === "overview" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
              <h2 className="text-base font-semibold mb-1 flex items-center gap-2">
                <PhoneCall className="h-4 w-4 text-indigo-400" />
                Single Outbound Call Trigger
              </h2>
              <p className="text-xs text-slate-400 mb-5">
                Active Voice (<span className="text-slate-200">{activeVoiceLabel}</span>) se turant call lagayein.
              </p>

              <form onSubmit={handleSingleCall} className="space-y-4">
                <div>
                  <label className="block text-xs text-slate-400 mb-1">Contact / SHG Leader Name</label>
                  <input
                    type="text"
                    required
                    placeholder="e.g., Sunita Devi"
                    value={contactName}
                    onChange={(e) => setContactName(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm focus:outline-none focus:border-indigo-500"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1">Mobile Number (+91)</label>
                  <input
                    type="text"
                    required
                    placeholder="+919876543210"
                    value={phoneNumber}
                    onChange={(e) => setPhoneNumber(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm focus:outline-none focus:border-indigo-500"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1">Village / Block Name</label>
                  <input
                    type="text"
                    placeholder="e.g., Babupur, Lucknow"
                    value={villageName}
                    onChange={(e) => setVillageName(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm focus:outline-none focus:border-indigo-500"
                  />
                </div>
                <button
                  type="submit"
                  className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 font-medium text-sm transition flex items-center justify-center gap-2"
                >
                  <PhoneCall className="h-4 w-4" />
                  Call Now with AI Agent
                </button>
              </form>
            </div>

            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 flex flex-col justify-between">
              <div>
                <h2 className="text-base font-semibold mb-1 flex items-center gap-2">
                  <Upload className="h-4 w-4 text-emerald-400" />
                  Automated Bulk Dialer (CSV / Excel)
                </h2>
                <p className="text-xs text-slate-400 mb-5">
                  CSV upload karte hi background worker har 15 second mein ek-ek karke auto-call lagayega (with auto-retry).
                </p>

                <form onSubmit={handleCsvUpload} className="space-y-4">
                  <div className="border-2 border-dashed border-slate-800 rounded-xl p-8 text-center hover:border-slate-700 transition">
                    <input
                      type="file"
                      accept=".csv,.xlsx,.xls"
                      onChange={(e) => setCsvFile(e.target.files?.[0] || null)}
                      className="text-xs text-slate-400 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-slate-800 file:text-slate-200 hover:file:bg-slate-700"
                    />
                    <p className="text-xs text-slate-500 mt-3">
                      {csvFile ? `Selected: ${csvFile.name}` : "Columns: contact_name, phone_number, village_name"}
                    </p>
                  </div>
                  <button
                    type="submit"
                    disabled={!csvFile}
                    className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 font-medium text-sm transition"
                  >
                    Upload & Start Auto-Dialing
                  </button>
                </form>
              </div>
              <div className="mt-6 p-3.5 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-400 flex items-center gap-2">
                <Clock className="h-4 w-4 text-amber-400 shrink-0" />
                <span>DND & 24h Reminders Active: Auto-dialer 9 AM–8 PM chalta hai aur kal ki meetings ke liye WhatsApp reminder bhejta hai.</span>
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: BOOKED SHG MEETINGS + GOOGLE MAPS ROUTE PLANNER */}
        {activeTab === "meetings" && (
          <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden">
            <div className="p-5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-semibold">Confirmed SHG Village Meetings</h2>
              <div className="flex flex-wrap gap-2">
                {routeUrl && (
                  <a
                    href={routeUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-medium transition"
                  >
                    <MapPin className="h-3.5 w-3.5" />
                    Field Team Google Maps Route
                  </a>
                )}
                <a
                  href={`${API_BASE}/api/export/meetings`}
                  className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-medium transition"
                >
                  <Download className="h-3.5 w-3.5" />
                  Export Excel / CSV
                </a>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-950 text-slate-400 text-xs uppercase">
                  <tr>
                    <th className="px-5 py-3">Booking ID</th>
                    <th className="px-5 py-3">Contact Name</th>
                    <th className="px-5 py-3">Village & SHG Group</th>
                    <th className="px-5 py-3">Date & Time</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">WhatsApp Reminder</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {meetings.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-5 py-8 text-center text-slate-500">
                        Abhi tak koi meeting book nahi hui hai.
                      </td>
                    </tr>
                  ) : (
                    meetings.map((m) => (
                      <tr key={m.id} className="hover:bg-slate-800/40">
                        <td className="px-5 py-3.5 font-mono text-indigo-400">{m.booking_code}</td>
                        <td className="px-5 py-3.5 font-medium">{m.contact_name}</td>
                        <td className="px-5 py-3.5">
                          {m.village_name} <span className="text-slate-400">({m.shg_group_name})</span>
                        </td>
                        <td className="px-5 py-3.5">
                          {m.preferred_date} • {m.preferred_time}
                        </td>
                        <td className="px-5 py-3.5">
                          <span className="px-2.5 py-1 rounded-full text-xs bg-emerald-500/10 text-emerald-400">
                            {m.status}
                          </span>
                        </td>
                        <td className="px-5 py-3.5">
                          <button
                            onClick={() => triggerManualReminder(m.id)}
                            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-emerald-300"
                          >
                            <BellRing className="h-3.5 w-3.5" />
                            Send Reminder
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 3: CALL LOGS & TRANSCRIPTS */}
        {activeTab === "calls" && (
          <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden">
            <div className="p-5 border-b border-slate-800 flex items-center justify-between">
              <h2 className="font-semibold">Call Logs & AI Summaries</h2>
              <a
                href={`${API_BASE}/api/export/calls`}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-medium transition"
              >
                <Download className="h-3.5 w-3.5" />
                Export Call Report
              </a>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-950 text-slate-400 text-xs uppercase">
                  <tr>
                    <th className="px-5 py-3">Room / ID</th>
                    <th className="px-5 py-3">Contact</th>
                    <th className="px-5 py-3">Phone</th>
                    <th className="px-5 py-3">Sentiment</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {calls.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-5 py-8 text-center text-slate-500">
                        Abhi tak koi call log record nahi hua hai.
                      </td>
                    </tr>
                  ) : (
                    calls.map((c) => (
                      <tr key={c.id} className="hover:bg-slate-800/40">
                        <td className="px-5 py-3.5 font-mono text-xs text-slate-400">{c.room_name}</td>
                        <td className="px-5 py-3.5 font-medium">{c.contact_name}</td>
                        <td className="px-5 py-3.5">{c.phone_number}</td>
                        <td className="px-5 py-3.5">
                          <span
                            className={`px-2 py-0.5 rounded text-xs ${
                              c.sentiment === "POSITIVE"
                                ? "bg-emerald-500/10 text-emerald-400"
                                : c.sentiment === "NEGATIVE"
                                ? "bg-rose-500/10 text-rose-400"
                                : "bg-slate-800 text-slate-300"
                            }`}
                          >
                            {c.sentiment}
                          </span>
                        </td>
                        <td className="px-5 py-3.5">{c.status}</td>
                        <td className="px-5 py-3.5">
                          <button
                            onClick={() => setSelectedCall(c)}
                            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs"
                          >
                            <Eye className="h-3.5 w-3.5" />
                            View Transcript
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 4: VOICE, PROMPT & KNOWLEDGE BASE */}
        {activeTab === "brain" && (
          <div className="space-y-6">
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
              <h2 className="text-base font-semibold mb-1 flex items-center gap-2">
                <Volume2 className="h-4 w-4 text-indigo-400" />
                Agent Voice Selector & Custom Voice Cloning
              </h2>
              <p className="text-xs text-slate-400 mb-5">
                Male/Female voice chunein ya Cartesia par clone ki gayi apni khud ki Voice ID paste karein.
              </p>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
                <button
                  type="button"
                  onClick={() => handleVoiceChange("male")}
                  className={`p-4 rounded-xl border text-left transition ${
                    voiceGender === "male"
                      ? "bg-indigo-600/15 border-indigo-500 text-white"
                      : "bg-slate-950 border-slate-800 text-slate-400 hover:border-slate-700"
                  }`}
                >
                  <p className="font-semibold text-sm">Male Voice (Himanshu)</p>
                  <p className="text-xs opacity-75 mt-1">Confident & polite Indian male coordinator</p>
                </button>

                <button
                  type="button"
                  onClick={() => handleVoiceChange("female")}
                  className={`p-4 rounded-xl border text-left transition ${
                    voiceGender === "female"
                      ? "bg-pink-600/15 border-pink-500 text-white"
                      : "bg-slate-950 border-slate-800 text-slate-400 hover:border-slate-700"
                  }`}
                >
                  <p className="font-semibold text-sm">Female Voice (Ananya)</p>
                  <p className="text-xs opacity-75 mt-1">Warm & respectful Indian female coordinator</p>
                </button>

                <div>
                  <label className="block text-xs text-slate-400 mb-1">Custom / Cloned Cartesia Voice ID</label>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      placeholder="Paste Cloned Voice UUID"
                      value={customVoiceId}
                      onChange={(e) => setCustomVoiceId(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs focus:outline-none focus:border-indigo-500"
                    />
                    <button
                      type="button"
                      onClick={() => handleVoiceChange(voiceGender)}
                      className="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-medium"
                    >
                      Apply
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
                <h2 className="text-base font-semibold mb-1">No-Code System Prompt Override</h2>
                <p className="text-xs text-slate-400 mb-4">
                  Bina code khole agent ki personality aur instructions yahan se update karein.
                </p>
                <form onSubmit={handleSavePrompt} className="space-y-4">
                  <textarea
                    rows={7}
                    placeholder="Khali chhodne par default prompts.py use hoga..."
                    value={customPrompt}
                    onChange={(e) => setCustomPrompt(e.target.value)}
                    className="w-full p-3.5 rounded-xl bg-slate-950 border border-slate-800 text-xs font-mono focus:outline-none focus:border-indigo-500"
                  />
                  <button
                    type="submit"
                    className="px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-medium transition"
                  >
                    Save Live Prompt
                  </button>
                </form>
              </div>

              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
                <h2 className="text-base font-semibold mb-1">Upload Business Knowledge (PDF / TXT)</h2>
                <p className="text-xs text-slate-400 mb-4">
                  Nayi scheme details, FAQs, ya PDFs upload karke agent ka knowledge base badhayein.
                </p>
                <form onSubmit={handleDocUpload} className="space-y-4">
                  <div className="border-2 border-dashed border-slate-800 rounded-xl p-8 text-center">
                    <input
                      type="file"
                      accept=".pdf,.txt"
                      onChange={(e) => setDocFile(e.target.files?.[0] || null)}
                      className="text-xs text-slate-400 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-slate-800 file:text-slate-200"
                    />
                    <p className="text-xs text-slate-500 mt-3">
                      {docFile ? `Selected: ${docFile.name}` : "Supports .PDF and .TXT documents"}
                    </p>
                  </div>
                  <button
                    type="submit"
                    disabled={!docFile}
                    className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-sm font-medium transition"
                  >
                    Upload to Knowledge Base
                  </button>
                </form>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Transcript & AI Summary Modal */}
      {selectedCall && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-2xl w-full p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="font-semibold">{selectedCall.contact_name} ({selectedCall.phone_number})</h3>
                <p className="text-xs text-slate-400 font-mono">{selectedCall.room_name}</p>
              </div>
              <button onClick={() => setSelectedCall(null)} className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="p-3.5 rounded-xl bg-indigo-500/10 border border-indigo-500/20">
              <p className="text-xs font-semibold text-indigo-300 mb-1">AI Call Summary ({selectedCall.sentiment})</p>
              <p className="text-sm text-slate-200">{selectedCall.ai_summary || "No summary generated yet."}</p>
            </div>

            <div>
              <p className="text-xs font-semibold text-slate-400 mb-2">Full Conversation Transcript</p>
              <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 max-h-60 overflow-y-auto text-xs space-y-2 whitespace-pre-wrap font-mono text-slate-300">
                {selectedCall.transcript || "Transcript is empty."}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
