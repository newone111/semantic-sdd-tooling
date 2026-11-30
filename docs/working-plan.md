# Arish-v4 Working Plan

**Version:** 2.0 - Production Ready
**Created:** 2026-03-22
**Updated:** 2026-03-22
**Status:** Ready for Implementation
**Based on:**
- `initial-enhancement.md` - Backend specifications (v2.0)
- `ui-specification.md` - UI specifications (v2.0)

---

## CRITICAL IMPLEMENTATION RULES

### 🚫 ABSOLUTELY NO MOCKUPS/STUBS/PLACEHOLDERS

**Definition of Done for EVERY task:**
1. ✅ **Backend API complete** - Endpoint implemented and tested
2. ✅ **UI component complete** - Connected to real API
3. ✅ **Loading states** - Handled during async operations
4. ✅ **Error states** - Meaningful error messages displayed
5. ✅ **Validation** - Client-side and server-side validation
6. ✅ **Tests passing** - Unit, integration, and E2E tests
7. ✅ **No hardcoded data** - All data from API/database
8. ✅ **No TODO comments** - All functionality complete

### ✅ VERIFICATION CHECKLIST (Per Task)

Before marking any task as complete:

```markdown
## Task Verification: [Task ID] [Task Name]

### Backend Verification
- [ ] API endpoint implemented
- [ ] Database schema updated (if needed)
- [ ] Input validation implemented
- [ ] Error handling implemented
- [ ] Unit tests written and passing
- [ ] Integration tests written and passing
- [ ] API documented (OpenAPI/Swagger)

### Frontend Verification
- [ ] Component implemented
- [ ] Connected to real API endpoint
- [ ] Loading state implemented
- [ ] Error state implemented
- [ ] Form validation (if applicable)
- [ ] Unit tests written and passing
- [ ] E2E test written and passing

### Data Verification
- [ ] No hardcoded values in component
- [ ] All data fetched from API
- [ ] State management (Zustand) working
- [ ] Reactive updates working
- [ ] Query invalidation working

### Manual Testing
- [ ] Tested happy path
- [ ] Tested error scenarios
- [ ] Tested edge cases
- [ ] Tested with real data
```

### 🚫 NO DEFAULTS WITHOUT CONFIGURATION

**Every setting must be:**
1. ✅ **Stored in database** - `system_settings` table
2. ✅ **Configurable via UI** - Settings page exists
3. ✅ **Validated** - Input validation on save
4. ✅ **Documented** - Setting purpose and options

---

## Project Overview

**Goal:** Transform LibreChat v0.8.4 into Arish AI Construction Platform

**Timeline:** 13 weeks (~3 months)  
**Total Effort:** 96-115 days (Backend: 35-49 days, UI: 61-66 days)

**Development Strategy:** Parallel backend + UI development with weekly integration

---

## Phase Structure

```
Week 1-3:   Phase 1 - Foundation
            ├── Backend: LLM Gateway, SearXNG, Side Menu APIs
            └── UI: LLM Providers Settings, Side Navigation

Week 4-7:   Phase 2 - RAG & Search
            ├── Backend: RAG Collections, Chat Extensions, Firecrawl
            └── UI: Knowledgebase, Chat Search Integration

Week 8-13:  Phase 3 - Advanced Features
            ├── Backend: Blueprints Takeoff, Deep Research
            └── UI: Blueprints Interface, Deep Research Interface
```

---

## Detailed Task Breakdown

### PHASE 1: Foundation (Week 1-3)

#### Week 1

**Backend Tasks:**

| Task ID | Task | Component | API Endpoint | Est. Hours | Status | Verification |
|---------|------|-----------|--------------|------------|--------|--------------|
| BE-1.1 | Create database migration for LLM providers | Database | N/A | 4 | ⬜ Not Started | [ ] Migration tested [ ] Rollback tested |
| BE-1.2 | Implement API key encryption utility | Security | N/A | 3 | ⬜ Not Started | [ ] Encrypt/decrypt tested [ ] Key rotation tested |
| BE-1.3 | Build providers CRUD API | API | `GET/POST/PUT/DELETE /api/settings/providers` | 6 | ⬜ Not Started | [ ] All endpoints tested [ ] Validation tested |
| BE-1.4 | Implement OpenAI provider | Provider | `POST /api/settings/providers/:id/test` | 3 | ⬜ Not Started | [ ] Connection test works [ ] Models import works |
| BE-1.5 | Implement Google provider | Provider | `POST /api/settings/providers/:id/test` | 3 | ⬜ Not Started | [ ] Connection test works [ ] Models import works |
| BE-1.6 | Implement Anthropic provider | Provider | `POST /api/settings/providers/:id/test` | 3 | ⬜ Not Started | [ ] Connection test works [ ] Models import works |

**UI Tasks:**

| Task ID | Task | Component | API Connection | Est. Hours | Status | Verification |
|---------|------|-----------|----------------|------------|--------|--------------|
| UI-8.1 | Create ArishLayout container | Layout | N/A | 4 | ⬜ Not Started | [ ] Renders correctly [ ] Responsive |
| UI-8.2 | Build Sidebar navigation | Layout | N/A | 6 | ⬜ Not Started | [ ] Navigation works [ ] Submenus work |
| UI-8.3 | Implement MainMenu + MenuItem | Layout | N/A | 4 | ⬜ Not Started | [ ] All items render [ ] Active state works |
| UI-1.1 | Create LLMProvidersPage container | Settings | `GET /api/settings/providers` | 4 | ⬜ Not Started | [ ] Data loads [ ] Loading state works |
| UI-1.7 | Build Zustand store for LLM providers | State | N/A (UI state only) | 6 | ⬜ Not Started | [ ] State updates [ ] No hardcoded data |

**Integration Checkpoints:**
- [ ] **BE-1.3 + UI-1.1**: Provider list displays real data from API
- [ ] **BE-1.3 + UI-8.2**: Navigation routes to settings page
- [ ] **BE-1.2 + UI-1.1**: API keys encrypted in transit and storage

**Week 1 Verification Checklist:**
```markdown
## Week 1 Verification

### Backend Tests
- [ ] BE-1.1: Database migration tested (up/down)
- [ ] BE-1.2: Encryption utility unit tests passing
- [ ] BE-1.3: Provider CRUD API integration tests passing
- [ ] BE-1.4: OpenAI provider connection test passing
- [ ] BE-1.5: Google provider connection test passing
- [ ] BE-1.6: Anthropic provider connection test passing

### Frontend Tests
- [ ] UI-8.1: Layout component renders without errors
- [ ] UI-8.2: Sidebar navigation E2E test passing
- [ ] UI-8.3: Menu items E2E test passing
- [ ] UI-1.1: Providers page loads real data
- [ ] UI-1.7: Zustand store updates verified

### Integration Tests
- [ ] Provider list fetches from API (no mock data)
- [ ] Creating provider via UI updates database
- [ ] Deleting provider via UI removes from database
- [ ] Navigation to settings page works
```

---

#### Week 2

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-1.7 | Implement OpenRouter provider | Provider | 3 | ⬜ Not Started |
| BE-1.8 | Implement Grok (xAI) provider | Provider | 3 | ⬜ Not Started |
| BE-1.9 | Implement Ollama provider | Provider | 3 | ⬜ Not Started |
| BE-1.10 | Implement LM Studio provider | Provider | 3 | ⬜ Not Started |
| BE-1.11 | Build models API (fetch/import) | API | 4 | ⬜ Not Started |
| BE-1.12 | Implement settings management API | API | 4 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-1.2 | Build ProviderList + ProviderCard | Settings | 6 | ⬜ Not Started |
| UI-1.3 | Create ProviderDialog + form | Settings | 8 | ⬜ Not Started |
| UI-1.4 | Implement ApiKeyInput (encrypted) | Settings | 4 | ⬜ Not Started |
| UI-1.5 | Build TestConnection component | Settings | 3 | ⬜ Not Started |
| UI-8.4 | Implement SubMenu (expandable) | Layout | 4 | ⬜ Not Started |

**Integration:**
- [ ] Test provider connection testing
- [ ] Verify model import from APIs
- [ ] Test settings persistence

---

#### Week 3

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-2.1 | Create SearXNG Docker compose | DevOps | 2 | ⬜ Not Started |
| BE-2.2 | Configure SearXNG settings | DevOps | 2 | ⬜ Not Started |
| BE-2.3 | Implement SearXNG search provider | Service | 3 | ⬜ Not Started |
| BE-8.1 | Build system health check API | API | 3 | ⬜ Not Started |
| BE-8.2 | Implement dashboard metrics API | API | 3 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-1.6 | Create ModelSettings UI | Settings | 4 | ⬜ Not Started |
| UI-1.8 | API integration for LLM providers | Integration | 4 | ⬜ Not Started |
| UI-1.9 | Implement loading/error states | UX | 2 | ⬜ Not Started |
| UI-2.1 | Build SearchSettingsPage | Settings | 3 | ⬜ Not Started |
| UI-2.2 | Create SearchProviderSelect | Settings | 2 | ⬜ Not Started |
| UI-8.5 | Build SystemStatus panel | Dashboard | 4 | ⬜ Not Started |

**Integration:**
- [ ] Test SearXNG integration
- [ ] Verify system health monitoring
- [ ] **Phase 1 Demo & Review**

---

### PHASE 2: RAG & Search (Week 4-7)

#### Week 4

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-4.1 | Create RAG collections database schema | Database | 4 | ⬜ Not Started |
| BE-4.2 | Implement collections CRUD API | API | 6 | ⬜ Not Started |
| BE-4.3 | Build file upload endpoint | API | 4 | ⬜ Not Started |
| BE-4.4 | Implement chunking service | Service | 6 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-4.1 | Create KnowledgebasePage container | RAG | 4 | ⬜ Not Started |
| UI-4.2 | Build CollectionsList + cards | RAG | 6 | ⬜ Not Started |
| UI-4.3 | Create CollectionCreate dialog | RAG | 6 | ⬜ Not Started |
| UI-4.16 | Build Zustand store for RAG | State | 10 | ⬜ Not Started |

**Integration:**
- [ ] Test collection creation
- [ ] Verify file upload flow

---

#### Week 5

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-4.5 | Implement hybrid search service | Service | 8 | ⬜ Not Started |
| BE-4.6 | Build retrieval settings API | API | 4 | ⬜ Not Started |
| BE-4.7 | Implement chunk preview API | API | 4 | ⬜ Not Started |
| BE-4.8 | Add re-embedding functionality | Service | 4 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-4.4 | Create CollectionDetail page | RAG | 8 | ⬜ Not Started |
| UI-4.5 | Build FileList + FileItem | RAG | 6 | ⬜ Not Started |
| UI-4.6 | Implement FileStatus + progress | RAG | 4 | ⬜ Not Started |
| UI-4.12 | Create SearchPanel | RAG | 8 | ⬜ Not Started |

**Integration:**
- [ ] Test hybrid search
- [ ] Verify chunk preview
- [ ] Test search functionality

---

#### Week 6

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-4.9 | Implement collection settings API | API | 4 | ⬜ Not Started |
| BE-4.10 | Add cache management | Service | 3 | ⬜ Not Started |
| BE-3.1 | Create Firecrawl Docker compose | DevOps | 2 | ⬜ Not Started |
| BE-3.2 | Implement Firecrawl scraping service | Service | 4 | ⬜ Not Started |
| BE-5.1 | Extend chat API with search modes | API | 4 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-4.7 | Create CollectionSettings tabs | RAG | 8 | ⬜ Not Started |
| UI-4.8 | Build ChunkSettings form | RAG | 4 | ⬜ Not Started |
| UI-4.9 | Implement RetrievalSettings form | RAG | 4 | ⬜ Not Started |
| UI-4.13 | Build SearchResults display | RAG | 6 | ⬜ Not Started |
| UI-5.1 | Create SearchModeToggle | Chat | 3 | ⬜ Not Started |

**Integration:**
- [ ] Test Firecrawl integration
- [ ] Verify chat search modes
- [ ] Test collection settings

---

#### Week 7

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-5.2 | Implement RAG search integration | Service | 6 | ⬜ Not Started |
| BE-5.3 | Implement web search integration | Service | 6 | ⬜ Not Started |
| BE-5.4 | Build hybrid search orchestration | Service | 6 | ⬜ Not Started |
| BE-5.5 | Create context-only file upload | API | 4 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-4.10 | Build WeightsSettings sliders | RAG | 3 | ⬜ Not Started |
| UI-4.11 | Create ChunkPreview component | RAG | 6 | ⬜ Not Started |
| UI-4.14 | Build UploadPanel | RAG | 6 | ⬜ Not Started |
| UI-4.15 | Implement UploadQueue + progress | RAG | 4 | ⬜ Not Started |
| UI-5.2 | Create RAGCollectionSelect | Chat | 3 | ⬜ Not Started |
| UI-5.6 | Build MessageSources display | Chat | 6 | ⬜ Not Started |

**Integration:**
- [ ] Test hybrid chat search
- [ ] Verify context file upload
- [ ] **Phase 2 Demo & Review**

---

### PHASE 3: Advanced Features (Week 8-13)

#### Week 8

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-6.1 | Create takeoff database tables | Database | 4 | ⬜ Not Started |
| BE-6.2 | Implement blueprint upload endpoint | API | 4 | ⬜ Not Started |
| BE-6.3 | Build Vision LLM analysis service | Service | 8 | ⬜ Not Started |
| BE-6.4 | Implement CSV parsing | Service | 3 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-5.3 | Create SearchProviderSelect | Chat | 2 | ⬜ Not Started |
| UI-5.4 | Build ChatSettings panel | Chat | 4 | ⬜ Not Started |
| UI-5.7 | Implement SourceList + SourceExpand | Chat | 5 | ⬜ Not Started |
| UI-5.8 | Create ContextFilesPanel | Chat | 4 | ⬜ Not Started |
| UI-6.1 | Build BlueprintsPage container | Takeoff | 3 | ⬜ Not Started |

**Integration:**
- [ ] Test vision analysis
- [ ] Verify chat sources display

---

#### Week 9

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-6.5 | Implement component management API | API | 6 | ⬜ Not Started |
| BE-6.6 | Build BOM/BOQ export functionality | Service | 6 | ⬜ Not Started |
| BE-7.1 | Create research session database | Database | 4 | ⬜ Not Started |
| BE-7.2 | Implement research service orchestration | Service | 8 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-6.2 | Create BlueprintUpload + dropzone | Takeoff | 5 | ⬜ Not Started |
| UI-6.3 | Build FilePreview (PDF) | Takeoff | 4 | ⬜ Not Started |
| UI-6.4 | Implement AnalysisProgress steps | Takeoff | 3 | ⬜ Not Started |
| UI-6.5 | Create QuantityReview page | Takeoff | 8 | ⬜ Not Started |
| UI-6.6 | Build CategoryTabs | Takeoff | 3 | ⬜ Not Started |

**Integration:**
- [ ] Test BOM export
- [ ] Verify research orchestration

---

#### Week 10

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-7.3 | Integrate SearXNG search | Integration | 4 | ⬜ Not Started |
| BE-7.4 | Integrate RAG collection search | Integration | 4 | ⬜ Not Started |
| BE-7.5 | Integrate Firecrawl scraping | Integration | 6 | ⬜ Not Started |
| BE-7.6 | Build answer synthesis with LLM | Service | 6 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-6.7 | Build ComponentTable (editable) | Takeoff | 8 | ⬜ Not Started |
| UI-6.8 | Implement editable cells | Takeoff | 6 | ⬜ Not Started |
| UI-6.9 | Create Confidence indicators | Takeoff | 2 | ⬜ Not Started |
| UI-6.10 | Build SummaryPanel | Takeoff | 3 | ⬜ Not Started |
| UI-7.1 | Create DeepResearchPage container | Research | 4 | ⬜ Not Started |
| UI-7.2 | Build ResearchForm | Research | 6 | ⬜ Not Started |

**Integration:**
- [ ] Test answer synthesis
- [ ] Verify Firecrawl integration

---

#### Week 11

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-7.7 | Implement research history API | API | 4 | ⬜ Not Started |
| BE-7.8 | Build report generation | Service | 6 | ⬜ Not Started |
| BE-7.9 | Implement export functionality | Service | 4 | ⬜ Not Started |
| BE-7.10 | Add chat with research results | API | 4 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-6.11 | Create ReviewActions | Takeoff | 2 | ⬜ Not Started |
| UI-6.12 | Build BOMExport dialog | Takeoff | 4 | ⬜ Not Started |
| UI-7.3 | Implement QueryInput (large text) | Research | 2 | ⬜ Not Started |
| UI-7.4 | Create SearchModeSelector | Research | 4 | ⬜ Not Started |
| UI-7.5 | Build ProviderSelector | Research | 2 | ⬜ Not Started |
| UI-7.6 | Implement ResearchOptions form | Research | 4 | ⬜ Not Started |

**Integration:**
- [ ] Test report generation
- [ ] Verify research chat

---

#### Week 12

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-7.11 | Add real-time progress updates (SSE) | Service | 6 | ⬜ Not Started |
| BE-7.12 | Implement contradiction detection | Service | 4 | ⬜ Not Started |
| BE-7.13 | Build source scoring | Service | 3 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-7.7 | Create ResearchProgress display | Research | 8 | ⬜ Not Started |
| UI-7.8 | Build ProgressSteps indicators | Research | 4 | ⬜ Not Started |
| UI-7.9 | Implement SourcesFound counter | Research | 2 | ⬜ Not Started |
| UI-7.10 | Create ResearchResults page | Research | 8 | ⬜ Not Started |
| UI-7.11 | Build AnswerSection | Research | 6 | ⬜ Not Started |

**Integration:**
- [ ] Test real-time updates
- [ ] Verify progress tracking

---

#### Week 13

**Backend Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| BE-FINAL | Final testing and bug fixes | All | 16 | ⬜ Not Started |
| BE-DOC | API documentation | Docs | 8 | ⬜ Not Started |

**UI Tasks:**

| Task ID | Task | Component | Est. Hours | Status |
|---------|------|-----------|------------|--------|
| UI-7.12 | Build SourcesList + cards | Research | 8 | ⬜ Not Started |
| UI-7.13 | Create ContradictionsPanel | Research | 4 | ⬜ Not Started |
| UI-7.14 | Build ReportView | Research | 8 | ⬜ Not Started |
| UI-7.15 | Implement ReportContent (markdown) | Research | 6 | ⬜ Not Started |
| UI-7.16 | Create ReportCitations | Research | 4 | ⬜ Not Started |
| UI-7.17 | Build ReportExport dialog | Research | 4 | ⬜ Not Started |
| UI-FINAL | Final testing and bug fixes | All | 24 | ⬜ Not Started |

**Integration:**
- [ ] End-to-end testing
- [ ] Performance optimization
- [ ] **Final Demo & Launch**

---

## Task Status Legend

| Symbol | Status | Description |
|--------|--------|-------------|
| ⬜ | Not Started | Task has not been started |
| 🔄 | In Progress | Task is currently being worked on |
| ✅ | Complete | Task is finished and tested |
| ⏸️ | Blocked | Task is blocked by dependency |
| ❌ | Cancelled | Task has been cancelled |

---

## Weekly Cadence

### Monday
- **Morning:** Weekly planning, review tasks
- **Afternoon:** Begin implementation

### Tuesday-Thursday
- **Daily:** 2-3 hour focused implementation blocks
- **End of day:** Update task status

### Friday
- **Morning:** Complete weekly tasks
- **Afternoon:** Integration testing, documentation
- **End of week:** Progress report

### Weekend
- **Optional:** Light review, planning next week

---

## Progress Tracking

### Weekly Status Report Template

```markdown
## Week [N] Status Report
**Date:** YYYY-MM-DD

### Completed This Week
- [Task ID] Task Name - ✅ Complete
- [Task ID] Task Name - ✅ Complete

### In Progress
- [Task ID] Task Name - 🔄 60% complete

### Blocked
- [Task ID] Task Name - ⏸️ Blocked by [reason]

### Test Results
- Backend tests: X/Y passing (Z%)
- UI tests: A/B passing (C%)
- Integration tests: D/E passing (F%)

### Next Week Priority
1. [Task ID] - High priority
2. [Task ID] - Medium priority
```

---

## Risk Management

### Identified Risks

| Risk | Impact | Probability | Mitigation |
|------|--------|-------------|------------|
| LibreChat upgrade breaks compatibility | High | Medium | Pin version, test upgrades early |
| SearXNG rate limiting | Medium | High | Use API keys, implement caching |
| Vision LLM accuracy for Hebrew | High | Medium | Fine-tune prompts, add manual review |
| Firecrawl resource intensive | Medium | Medium | Implement rate limiting |
| RAG performance with large collections | Medium | Medium | Pagination, caching |
| UI complexity exceeds estimates | Medium | Medium | Prioritize features, phase rollout |

### Contingency Plan

If behind schedule:
1. **Week 4:** Re-evaluate Phase 2 scope
2. **Week 7:** Re-evaluate Phase 3 scope
3. **Week 10:** Consider deferring non-critical features

---

## Quality Gates

### Before Moving to Next Phase

- [ ] All backend tests passing (>90% coverage)
- [ ] All UI tests passing
- [ ] Integration tests complete
- [ ] Documentation updated
- [ ] User acceptance testing complete
- [ ] Performance benchmarks met

### Performance Benchmarks

| Metric | Target | Measurement |
|--------|--------|-------------|
| RAG search latency | < 2 seconds | P95 |
| Web search latency | < 3 seconds | P95 |
| Blueprint analysis | < 30 seconds | Average |
| Deep research | < 5 minutes | Average |
| Page load time | < 2 seconds | P95 |
| API response time | < 500ms | P95 |

---

## Communication Plan

### Daily
- Update task status in working plan
- Document blockers

### Weekly
- Progress report
- Demo of completed features
- Plan next week

### Milestone
- Phase completion demo
- User acceptance testing
- Retrospective

---

## Tools & Resources

### Development
- **IDE:** VS Code / Cursor
- **Version Control:** Git
- **Package Manager:** npm / Bun
- **Testing:** Jest, Playwright, React Testing Library

### Project Management
- **Documentation:** Markdown files in `/docs`
- **Task Tracking:** This working plan
- **Communication:** [Define your channel]

### Testing
- **Backend:** Jest
- **UI:** React Testing Library
- **E2E:** Playwright
- **API:** Postman / curl

---

## Success Criteria

### Phase 1 Success
- [ ] LLM Gateway fully functional with 6+ providers
- [ ] Side menu navigation working
- [ ] Settings UI complete and tested
- [ ] System health monitoring active

### Phase 2 Success
- [ ] RAG collections management complete
- [ ] Hybrid search (RAG + Web) working
- [ ] Chat integration with sources
- [ ] Firecrawl scraping functional

### Phase 3 Success
- [ ] Blueprints takeoff complete with Vision LLM
- [ ] Deep research with multi-step process
- [ ] All UI components implemented
- [ ] End-to-end testing complete

### Overall Success
- [ ] All 8 enhancements implemented
- [ ] 90%+ test coverage
- [ ] Performance benchmarks met
- [ ] User acceptance testing passed
- [ ] Documentation complete

---

## Appendix: Quick Reference

### File Structure
```
docs/
├── initial-enhancement.md    # Backend specifications
├── ui-specification.md        # UI specifications
├── working-plan.md            # This file
└── todo.md                    # (if exists) Original requirements
```

### Key Directories
```
client/src/
├── components/
│   ├── Settings/             # LLM Providers, Search settings
│   ├── RAG/                  # Knowledgebase
│   ├── Chat/                 # Chat extensions
│   ├── Takeoff/              # Blueprints
│   ├── DeepResearch/         # Research
│   └── Layout/               # Side menu, dashboard
└── stores/                   # Zustand stores

api/server/
├── services/
│   ├── LLMGateway/           # LLM providers
│   ├── RAG/                  # Collections, search
│   ├── Chat/                 # Chat extensions
│   ├── Takeoff/              # Blueprints
│   └── DeepResearch/         # Research
└── routes/                   # API endpoints
```

### Environment Variables
```bash
# See initial-enhancement.md for complete list
LLM_GATEWAY_URL=http://api:3080/api/settings
SEARXNG_URL=http://searxng:8080
FIRECRAWL_URL=http://firecrawl-api:3002
RAG_API_URL=http://rag_api:8000
```

---

**Document Location:** `E:\Business\code\Arish-v4\docs\working-plan.md`  
**Status:** Ready for Implementation  
**Last Updated:** 2026-03-22  
**Next Review:** End of Week 1
