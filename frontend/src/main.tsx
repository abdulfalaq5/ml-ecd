import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "./styles.css";
import { AppProvider, useApp } from "./lib/ctx";
import { Layout } from "./components/ui";
import Login from "./pages/Login";
import Overview from "./pages/Overview";
import LiveMonitor from "./pages/LiveMonitor";
import ProfilDepth from "./pages/ProfilDepth";
import RiwayatEvent from "./pages/RiwayatEvent";
import DataUpload from "./pages/DataUpload";
import FormasiFG from "./pages/FormasiFG";
import ModelML from "./pages/ModelML";
import AnalisisAnomali from "./pages/AnalisisAnomali";
import Laporan from "./pages/Laporan";
import Pengaturan from "./pages/Pengaturan";
import StudiRathole from "./pages/StudiRathole";
import CasingMap from "./pages/CasingMap";
import Analytics from "./pages/Analytics";
import Panduan from "./pages/Panduan";
import Ramalan from "./pages/Ramalan";
import PwdBlackout from "./pages/PwdBlackout";
import TripPerformance from "./pages/TripPerformance";

function Guard() {
  const { user, can } = useApp();
  if (!user) return <Navigate to="/login" replace />;
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/monitor" element={<LiveMonitor />} />
        <Route path="/profil" element={<ProfilDepth />} />
        <Route path="/event" element={<RiwayatEvent />} />
        <Route path="/data" element={<DataUpload />} />
        <Route path="/formasi" element={<FormasiFG />} />
        {can("model_gate") && <Route path="/model" element={<ModelML />} />}
        <Route path="/anomali" element={<AnalisisAnomali />} />
        <Route path="/laporan" element={<Laporan />} />
        <Route path="/rathole" element={<StudiRathole />} />
        <Route path="/casing" element={<CasingMap />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/ramalan" element={<Ramalan />} />
        <Route path="/blackout" element={<PwdBlackout />} />
        <Route path="/trip" element={<TripPerformance />} />
        {can("users") && <Route path="/panduan" element={<Panduan />} />}
        {can("users") && <Route path="/pengaturan" element={<Pengaturan />} />}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AppProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/*" element={<Guard />} />
        </Routes>
      </AppProvider>
    </BrowserRouter>
  </StrictMode>,
);
