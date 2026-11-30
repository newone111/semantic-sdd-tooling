# Rebranding Plan: LibreChat → Arish

**Product Brand:** Arish  
**Company Name:** Vectura-AI  
**Document Created:** March 24, 2026  
**Status:** Planning Phase

---

## Executive Summary

This document outlines a comprehensive rebranding strategy to transform the existing LibreChat white-label application into **Arish**, a proprietary AI chat platform by **Vectura-AI**. The rebranding covers all visual, textual, and technical touchpoints across the application.

---

## 1. Current Branding Analysis

### 1.1 Existing Brand Elements

| Element | Current Value | Location |
|---------|---------------|----------|
| **Application Name** | LibreChat | package.json, index.html, manifest.json |
| **Company/Project** | LibreChat | All documentation, URLs |
| **Default App Title** | LibreChat | `.env.example`, config routes |
| **Logo** | logo.svg | `/client/public/assets/logo.svg` |
| **Favicons** | favicon-16x16.png, favicon-32x32.png | `/client/public/assets/` |
| **Apple Touch Icon** | apple-touch-icon-180x180.png | `/client/public/assets/` |
| **PWA Icons** | icon-192x192.png, maskable-icon.png | `/client/public/assets/` |
| **Theme Color** | #009688 | vite.config.ts (manifest) |
| **Background Color** | #000000 | vite.config.ts (manifest) |
| **Help URL** | https://librechat.ai | `.env.example`, config |
| **Email Domain** | @librechat.ai | `.env.example` |
| **Mongo DB Name** | LibreChat | `.env.example` |
| **Redis Key Prefix** | librechat | `.env.example` |

### 1.2 Brand Mentions by Category

#### **Frontend (Client)**
- `client/index.html` - Title tag, meta description
- `client/vite.config.ts` - PWA manifest configuration
- `client/src/locales/en/translation.json` - UI text strings
- `client/src/components/Nav/` - Navigation components
- `client/public/assets/` - All visual assets (logos, icons, favicons)

#### **Backend (API)**
- `api/server/routes/config.js` - App title configuration
- `api/server/services/AuthService.js` - Email templates, authentication
- `api/server/utils/sendEmail.js` - Email sender name
- `config/invite-user.js` - User invitation emails

#### **Configuration Files**
- `.env.example` - Environment variable defaults
- `librechat.example.yaml` - Application configuration
- `package.json` - Package name, repository, homepage
- `docker-compose.yml` - Service names

#### **Documentation**
- All `.md` files in `/docs/`
- `README.md`, `README.zh.md`
- `AGENTS.md`, `CLAUDE.md`
- Module implementation reports

#### **Packages**
- `packages/data-provider` - Types, constants, API endpoints
- `packages/data-schemas` - Database schemas
- `packages/api` - API utilities

---

## 2. Rebranding Strategy

### 2.1 Brand Identity Guidelines

| Element | New Value | Notes |
|---------|-----------|-------|
| **Product Name** | Arish | Primary user-facing brand |
| **Company Name** | Vectura-AI | Legal/corporate identity |
| **Full Product Name** | Arish by Vectura-AI | Marketing contexts |
| **Tagline** | [To be defined] | Suggested: "Intelligent Conversations, Elevated" |
| **Primary Color** | [Pending visual assets] | To replace #009688 |
| **Secondary Colors** | [Pending visual assets] | Complement primary |
| **Logo** | [Pending visual assets] | SVG format required |
| **Typography** | Inter (existing) | Maintain current font stack |

### 2.2 Brand Voice & Tone

- **Professional yet approachable**
- **Clear and concise** technical communication
- **User-centric** messaging
- **Modern and innovative** positioning

---

## 3. Implementation Phases

### Phase 1: Visual Assets (Priority: HIGH)

**Owner:** Design Team  
**Timeline:** Week 1

#### 3.1.1 Required Visual Assets

| Asset | Specifications | File Path | Status |
|-------|----------------|-----------|--------|
| **Primary Logo** | SVG format, scalable | `/client/public/assets/logo.svg` | ⏳ Pending |
| **Favicon 32x32** | PNG, 32x32px | `/client/public/assets/favicon-32x32.png` | ⏳ Pending |
| **Favicon 16x16** | PNG, 16x16px | `/client/public/assets/favicon-16x16.png` | ⏳ Pending |
| **Apple Touch Icon** | PNG, 180x180px | `/client/public/assets/apple-touch-icon-180x180.png` | ⏳ Pending |
| **PWA Icon 192** | PNG, 192x192px | `/client/public/assets/icon-192x192.png` | ⏳ Pending |
| **PWA Icon 512** | PNG, 512x512px | `/client/public/assets/icon-512x512.png` | ⏳ Pending |
| **Maskable Icon** | PNG, 512x512px (safe zone) | `/client/public/assets/maskable-icon.png` | ⏳ Pending |
| **OG Image** | PNG/JPG, 1200x630px | `/client/public/assets/og-image.png` | ⏳ Pending |
| **Login Background** | JPG/PNG, 1920x1080px | `/client/public/assets/login-bg.jpg` | ⏳ Optional |
| **Empty State Illustrations** | SVG | `/client/src/components/svg/` | ⏳ Optional |

#### 3.1.2 Logo Requirements

```
Format: SVG (primary) + PNG (fallbacks)
Dimensions: Scalable (SVG), Multiple sizes for PNG
Color Variants: 
  - Full color (primary)
  - Monochrome (light/dark modes)
  - Icon-only version (for mobile)
Safe Zone: 10% padding for maskable icon
```

#### 3.1.3 Design Guidelines

- **Logo Placement:**
  - Sidebar navigation (collapsed & expanded states)
  - Login/Register pages
  - Email headers
  - Settings pages
  - Export documents

- **Color Usage:**
  - Primary: Main CTAs, active states, links
  - Secondary: Accents, highlights
  - Neutral: Backgrounds, text

---

### Phase 2: Frontend Text & UI (Priority: HIGH)

**Owner:** Frontend Team  
**Timeline:** Week 1-2

#### 3.2.1 HTML & Meta Tags

**File:** `client/index.html`

```html
<!-- BEFORE -->
<title>LibreChat</title>
<meta name="description" content="LibreChat - An open source chat application..." />

<!-- AFTER -->
<title>Arish</title>
<meta name="description" content="Arish by Vectura-AI - Intelligent conversations, elevated" />
```

#### 3.2.2 PWA Manifest

**File:** `client/vite.config.ts`

```javascript
manifest: {
  name: 'Arish',
  short_name: 'Arish',
  display: 'standalone',
  background_color: '[NEW_BRAND_BG_COLOR]',
  theme_color: '[NEW_BRAND_THEME_COLOR]',
  icons: [/* updated paths */]
}
```

#### 3.2.3 Translation Strings

**File:** `client/src/locales/en/translation.json`

| Key | Current | New |
|-----|---------|-----|
| `com_agents_by_librechat` | "by LibreChat" | "by Vectura-AI" |
| [Add new keys] | - | `com_app_name`: "Arish" |
| [Add new keys] | - | `com_company_name`: "Vectura-AI" |

**Search Pattern:** All occurrences of "LibreChat" in translation files

#### 3.2.4 Component Updates

**Files to Review:**
- `client/src/components/Nav/Nav.tsx` - Logo component
- `client/src/components/Nav/NewChat.tsx` - Welcome message
- `client/src/components/Dashboard/` - Dashboard branding
- `client/src/components/Settings/` - Settings page titles

---

### Phase 3: Backend Configuration (Priority: HIGH)

**Owner:** Backend Team  
**Timeline:** Week 2

#### 3.3.1 Environment Variables

**File:** `.env.example`

```bash
# BEFORE
APP_TITLE=LibreChat
HELP_AND_FAQ_URL=https://librechat.ai
EMAIL_FROM=noreply@librechat.ai
MONGO_URI=mongodb://127.0.0.1:27017/LibreChat

# AFTER
APP_TITLE=Arish
HELP_AND_FAQ_URL=https://arish.ai  # or your support URL
EMAIL_FROM=noreply@vectura-ai.com
MONGO_URI=mongodb://127.0.0.1:27017/Arish
```

#### 3.3.2 Application Configuration

**File:** `librechat.example.yaml` → `arish.example.yaml`

```yaml
# Update all URLs and branding references
interface:
  customWelcome: 'Welcome to Arish! Enjoy your experience.'
  privacyPolicy:
    externalUrl: 'https://arish.ai/privacy-policy'
  termsOfService:
    externalUrl: 'https://arish.ai/tos'
    modalTitle: 'Terms of Service for Arish'
```

**Note:** Consider renaming configuration file to `arish.yaml` or keep generic name.

#### 3.3.3 Email Templates

**Files:**
- `api/server/utils/sendEmail.js`
- `config/invite-user.js`
- `api/server/services/AuthService.js`

Update all email sender names and app references.

---

### Phase 4: Documentation & Legal (Priority: MEDIUM)

**Owner:** Documentation Team  
**Timeline:** Week 2-3

#### 3.4.1 Documentation Files

| File | Action |
|------|--------|
| `README.md` | Update title, description, links |
| `README.zh.md` | Update title, description, links |
| `AGENTS.md` | Update project name |
| `CLAUDE.md` | Update project name |
| `docs/*.md` | Update all branding references |
| `FIXES_APPLIED.md` | Archive or update |

#### 3.4.2 Legal Documents

- **Terms of Service** - Update company name to Vectura-AI
- **Privacy Policy** - Update company name and contact info
- **License Files** - Update copyright holder
- **NOTICE Files** - Update attribution

#### 3.4.3 API Documentation

- Update OpenAPI specs
- Update JSDoc comments
- Update README files in packages

---

### Phase 5: Package & Build Configuration (Priority: MEDIUM)

**Owner:** DevOps Team  
**Timeline:** Week 3

#### 3.5.1 Package.json Updates

**File:** `package.json`

```json
{
  "name": "arish",
  "productName": "Arish",
  "author": "Vectura-AI",
  "homepage": "https://arish.ai",
  "repository": {
    "url": "git+https://github.com/vectura-ai/arish.git"
  },
  "bugs": {
    "url": "https://github.com/vectura-ai/arish/issues"
  }
}
```

#### 3.5.2 Docker Configuration

**Files:**
- `docker-compose.yml` - Service names, container names
- `Dockerfile` - Labels, metadata
- `docker/` subdirectories - Update references

#### 3.5.3 Build Scripts

- `build-local.ps1`, `build-local.sh`
- `BUILD-*.bat`, `BUILD-*.sh`
- Update any hardcoded references

---

### Phase 6: Database & Storage (Priority: LOW)

**Owner:** Backend Team  
**Timeline:** Week 3-4

#### 3.6.1 Database Migration

**MongoDB:**
```javascript
// Option 1: New database (recommended)
// MONGO_URI=mongodb://127.0.0.1:27017/Arish

// Option 2: Rename existing (requires downtime)
// db.copyDatabase("LibreChat", "Arish")
```

**Redis:**
```bash
# Update in .env
REDIS_KEY_PREFIX=arish
```

#### 3.6.2 Data Migration Script

Create migration script for:
- User collections
- Conversation data
- Settings preservation

---

### Phase 7: Testing & QA (Priority: HIGH)

**Owner:** QA Team  
**Timeline:** Week 4

#### 3.7.1 Visual Testing Checklist

- [ ] Logo displays correctly in all sizes
- [ ] Favicons appear in browser tabs
- [ ] PWA icons work on mobile devices
- [ ] Color theme is consistent across pages
- [ ] Dark/Light mode compatibility
- [ ] Email templates render correctly

#### 3.7.2 Functional Testing

- [ ] Login/Register flows
- [ ] Email verification
- [ ] Password reset emails
- [ ] Export functionality
- [ ] PWA installation
- [ ] Mobile responsive design

#### 3.7.3 Regression Testing

Run existing test suites:
```bash
npm run test:client
npm run test:api
npm run e2e:ci
```

Update test snapshots where branding appears.

---

## 4. Technical Implementation Details

### 4.1 File-by-File Changes

#### Critical Files (Must Update)

| # | File Path | Changes Required |
|---|-----------|------------------|
| 1 | `client/index.html` | Title, meta description |
| 2 | `client/vite.config.ts` | PWA manifest config |
| 3 | `.env.example` | APP_TITLE, URLs, emails |
| 4 | `package.json` | Name, author, repository |
| 5 | `librechat.example.yaml` | All branding text |
| 6 | `client/src/locales/en/translation.json` | UI strings |
| 7 | `api/server/routes/config.js` | Default app title |
| 8 | `api/server/services/AuthService.js` | Email templates |

#### Secondary Files (Should Update)

| # | File Path | Changes Required |
|---|-----------|------------------|
| 9 | `README.md` | Project name, description |
| 10 | `docs/*.md` | Documentation references |
| 11 | `docker-compose.yml` | Service names |
| 12 | `Dockerfile` | Labels, metadata |
| 13 | `config/invite-user.js` | Email content |
| 14 | `api/server/utils/sendEmail.js` | Sender name |

### 4.2 Search & Replace Patterns

**Global Search Patterns:**

```bash
# Case-sensitive replacements
LibreChat → Arish
librechat → arish
LIBRECHAT → ARISH

# Company name
"LibreChat" → "Vectura-AI" (where appropriate)

# URLs
librechat.ai → arish.ai (or your domain)

# Email domain
@librechat.ai → @vectura-ai.com
```

**Regex Patterns:**

```regex
# Match app title in code
(APP_TITLE|appTitle|appName)\s*[=:]\s*['"]LibreChat['"]

# Match in HTML
<title>LibreChat<\/title>

# Match in JSON
"name":\s*"LibreChat"
```

### 4.3 Conditional Logic

Some replacements should be context-aware:

```javascript
// Example: Keep "LibreChat" in attribution comments
// BEFORE: // Original work by LibreChat team
// AFTER:  // Original work by LibreChat team (forked from)

// Example: Update user-facing text only
// BEFORE: res.json({ appTitle: 'LibreChat' })
// AFTER:  res.json({ appTitle: 'Arish' })
```

---

## 5. Visual Asset Guidelines

### 5.1 Logo Design Specifications

**Primary Logo:**
- Format: SVG (required), PNG (fallback)
- Aspect Ratio: [To be defined by designer]
- Clear Space: Minimum 1x logo height on all sides
- Minimum Size: 32px height for digital use

**Color Variations:**
1. **Full Color** - Primary brand colors
2. **Light Mode** - Dark version for light backgrounds
3. **Dark Mode** - Light version for dark backgrounds
4. **Monochrome** - Single color for specific use cases

**Usage Examples:**
```
Sidebar (expanded): [Logo] Arish
Sidebar (collapsed): [Logo icon only]
Login Page: [Logo centered, large]
Email Header: [Logo, small]
Mobile App Icon: [Logo icon, simplified]
```

### 5.2 Color Palette

**[Pending: Visual assets from design team]**

Expected deliverables:
- Primary color (hex, RGB, HSL)
- Secondary colors (2-3 options)
- Neutral palette (grays for UI)
- Semantic colors (success, warning, error, info)
- Dark mode variants
- Light mode variants

### 5.3 Iconography

**Style Guidelines:**
- Consistent stroke width (2px recommended)
- Rounded corners (4px radius)
- Material Design or similar influence
- 24x24px grid system

**Required Icons:**
- Chat/Message
- Settings/Gear
- User/Profile
- Upload/Cloud
- Search/Magnifying glass
- Menu/Hamburger
- Close/X
- Checkmark
- Error/Warning triangles

---

## 6. Rollout Plan

### 6.1 Pre-Launch Checklist

**Week 1-2: Asset Creation**
- [ ] Logo design finalized
- [ ] Color palette defined
- [ ] All icon sizes exported
- [ ] OG images created

**Week 2-3: Implementation**
- [ ] Frontend updates complete
- [ ] Backend configuration updated
- [ ] Documentation revised
- [ ] Legal documents updated

**Week 3-4: Testing**
- [ ] Visual QA complete
- [ ] Functional tests passing
- [ ] E2E tests updated
- [ ] Performance benchmarks met

**Week 4: Launch Preparation**
- [ ] Staging deployment verified
- [ ] Rollback plan documented
- [ ] Team trained on new branding
- [ ] Marketing materials ready

### 6.2 Launch Strategy

**Option A: Big Bang (Recommended)**
- All changes deployed simultaneously
- Single maintenance window
- Clear before/after distinction

**Option B: Phased Rollout**
- Visual assets first
- Text updates second
- Configuration changes last
- Lower risk, longer timeline

### 6.3 Post-Launch Activities

- Monitor error logs for broken references
- Collect user feedback on new design
- Update social media profiles
- Announce rebranding to users
- Update app store listings (if applicable)

---

## 7. Risk Mitigation

### 7.1 Technical Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Broken image links | High | Test all asset paths before deploy |
| Email delivery issues | High | Verify SPF/DKIM for new domain |
| Database migration failures | Critical | Full backup before migration |
| PWA installation breaks | Medium | Test on iOS/Android before launch |
| SEO impact | Medium | Implement 301 redirects if domain changes |

### 7.2 Brand Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Inconsistent branding | Medium | Create brand guidelines document |
| Logo quality issues | High | Export all sizes from vector source |
| Color accessibility | Medium | Test WCAG contrast ratios |
| User confusion | Low | Clear communication about changes |

### 7.3 Rollback Plan

**If issues occur:**

1. **Immediate Rollback (< 1 hour):**
   - Revert git commit
   - Restore database from backup
   - Redeploy previous version

2. **Partial Rollback:**
   - Disable specific features
   - Use feature flags
   - A/B test if needed

3. **Communication:**
   - Status page update
   - User notification
   - Internal team alert

---

## 8. Success Metrics

### 8.1 Technical Metrics

- ✅ Zero broken image links
- ✅ 100% test suite pass rate
- ✅ < 5% increase in page load time
- ✅ PWA installation success rate > 95%
- ✅ Email delivery rate > 99%

### 8.2 User Experience Metrics

- ✅ User satisfaction score > 4.5/5
- ✅ Zero critical usability issues
- ✅ Brand recognition > 80% (survey)
- ✅ Support ticket volume < baseline

### 8.3 Business Metrics

- ✅ Social media engagement increase
- ✅ Website traffic (if public)
- ✅ User retention rate maintained
- ✅ New user sign-ups maintained/increased

---

## 9. Team Responsibilities

| Role | Responsibilities | Team Member |
|------|------------------|-------------|
| **Project Manager** | Timeline, coordination, communication | [TBD] |
| **Designer** | Logo, icons, color palette, guidelines | [TBD] |
| **Frontend Lead** | UI updates, component changes | [TBD] |
| **Backend Lead** | Config, API, email templates | [TBD] |
| **DevOps** | Build, deployment, infrastructure | [TBD] |
| **QA Lead** | Testing strategy, execution | [TBD] |
| **Documentation** | Docs, legal, communications | [TBD] |

---

## 10. Visual Assets Request List

### 10.1 Immediate Needs (Required for Launch)

1. **Primary Logo (SVG + PNG)**
   - Full color version
   - Light/dark mode variants
   - Horizontal and stacked layouts

2. **Favicon Set**
   - 16x16px PNG
   - 32x32px PNG
   - 48x48px PNG (for Windows tiles)

3. **PWA Icons**
   - 192x192px PNG
   - 512x512px PNG
   - Maskable icon (512x512px with safe zone)

4. **Apple Touch Icon**
   - 180x180px PNG

5. **Social Media Images**
   - OG Image (1200x630px)
   - Twitter Card (1200x600px)

### 10.2 Optional Enhancements

1. **Illustrations**
   - Empty state graphics
   - Onboarding illustrations
   - Error state graphics

2. **Background Images**
   - Login page background
   - Dashboard hero image

3. **Marketing Assets**
   - Product screenshots
   - Demo video thumbnails
   - Presentation templates

---

## 11. Appendix

### A. File Inventory Spreadsheet

[Link to spreadsheet with complete file inventory]

### B. Brand Guidelines Template

[Link to brand guidelines document]

### C. Testing Checklist

[Link to detailed testing checklist]

### D. Communication Templates

- User announcement email
- Social media posts
- Internal team update
- Support team briefing

### E. Related Documentation

- `/docs/BUILD-GUIDE.md` - Build process reference
- `/docs/HYBRID-DEPLOYMENT.md` - Deployment configuration
- `/AGENTS.md` - Development guidelines
- `/CLAUDE.md` - Project context

---

## 12. Next Steps

1. **Review & Approve Plan** - Stakeholder sign-off
2. **Create Visual Assets** - Design team kickoff
3. **Setup Project Tracking** - Create tasks in project management tool
4. **Schedule Milestones** - Calendar invites for key dates
5. **Begin Phase 1** - Visual asset creation

---

**Document Owner:** [TBD]  
**Last Updated:** March 24, 2026  
**Version:** 1.0  
**Status:** Draft - Pending Review

---

## Contact & Support

For questions about this rebranding plan:
- **Project Manager:** [TBD]
- **Design Lead:** [TBD]
- **Technical Lead:** [TBD]

**Meeting Schedule:**
- Kickoff: [Date TBD]
- Weekly Check-ins: [Day/Time TBD]
- Launch Review: [Date TBD]
