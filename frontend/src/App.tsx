import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { AuthGate } from "./components/AuthGate";
import { StatusBar } from "./components/StatusBar";
import { ChatPage } from "./pages/ChatPage";
import { RepositoriesPage } from "./pages/RepositoriesPage";
import { RepositoryPage } from "./pages/RepositoryPage";
import { ToolsPage } from "./pages/ToolsPage";

export function App() {
  return <AuthGate>{(signOut) => <Shell signOut={signOut} />}</AuthGate>;
}

function Shell({ signOut }: { signOut: (() => void) | null }) {
  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">GitHub Intelligence</div>
        <nav aria-label="Main">
          <NavLink to="/chat">Chat</NavLink>
          <NavLink to="/repositories">Repositories</NavLink>
          <NavLink to="/tools">Tools</NavLink>
        </nav>
        <StatusBar />
        {signOut && (
          <button className="ghost" onClick={signOut}>
            Sign out
          </button>
        )}
      </header>
      <main className="content">
        <Routes>
          <Route path="/" element={<Navigate to="/chat" replace />} />
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/chat/:conversationId" element={<ChatPage />} />
          <Route path="/repositories" element={<RepositoriesPage />} />
          <Route path="/repositories/:owner/:repo" element={<RepositoryPage />} />
          <Route path="/tools" element={<ToolsPage />} />
          <Route path="*" element={<div className="page"><h1>Page not found</h1><p>Use the menu above.</p></div>} />
        </Routes>
      </main>
    </div>
  );
}
