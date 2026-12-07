import { Route, Routes } from 'react-router-dom'
import { WorkspaceProvider } from './context/WorkspaceContext'
import { DirectionProvider } from './lib/navigation'
import { AppLayout } from './components/AppLayout'
import EventsPage from './pages/EventsPage'
import AuditHomePage from './pages/AuditHomePage'
import CreatePage from './pages/CreatePage'
import DocumentsPage from './pages/DocumentsPage'
import VerifyPage from './pages/VerifyPage'
import AuditPage from './pages/AuditPage'
import GeneratePage from './pages/GeneratePage'
import RecoveryPage from './pages/RecoveryPage'
import HelpPage from './pages/HelpPage'
import { RecoveryDialog, WelcomeDialog } from './components/WorkspaceDialogs'

export default function App() {
  return (
    <WorkspaceProvider>
      <DirectionProvider>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="/" element={<AuditHomePage />} />
          <Route path="/audit" element={<AuditHomePage />} />
          <Route path="/create" element={<CreatePage />} />
          <Route path="/events" element={<EventsPage />} />
          <Route path="/events/:eventId/documents" element={<DocumentsPage />} />
          <Route path="/events/:eventId/verify" element={<VerifyPage />} />
          <Route path="/events/:eventId/audit" element={<AuditPage />} />
          <Route path="/events/:eventId/generate/:kind" element={<GeneratePage />} />
          <Route path="/recovery" element={<RecoveryPage />} />
          <Route path="/help" element={<HelpPage />} />
          <Route path="*" element={<AuditHomePage />} />
        </Route>
      </Routes>
      <WelcomeDialog />
      <RecoveryDialog />
      </DirectionProvider>
    </WorkspaceProvider>
  )
}
