# JavaScript to TypeScript Migration Roadmap

## Executive Summary

LibreChat is a monorepo with mixed JavaScript and TypeScript. The migration to TypeScript is **well underway** in the `/packages/*` directories (70-95% complete), but the legacy `/api` directory remains **91% JavaScript** with 734 JS files.

**Estimated total effort:** 12-18 months with 2-3 dedicated engineers

**Key enablers:**

- Extensive JSDoc type annotations (~1,600 lines in `typedefs.js`)
- No blocking patterns (no dynamic imports, no `any` abuse)
- 109 test files provide safety net
- Architecture already separates concerns (new code goes to `/packages/api`)

---

## Current State Analysis

### File Distribution

| Workspace                 | JS Files | TS Files | TypeScript % | Priority              |
| ------------------------- | -------- | -------- | ------------ | --------------------- |
| `/api`                    | 734      | 75       | **9%**       | 🔴 **Primary Target** |
| `/packages/api`           | 35       | 707      | **95%**      | 🟢 Nearly complete    |
| `/packages/data-schemas`  | 120      | 419      | **78%**      | 🟡 Continue migration |
| `/packages/data-provider` | 39       | 186      | **83%**      | 🟡 Continue migration |
| `/packages/client`        | 1,038    | 511      | **33%**      | 🟡 Medium priority    |
| `/client` (frontend)      | 2,470    | 918      | **27%**      | 🟡 Medium priority    |

### Largest JS Files in `/api`

| File                                      | Lines  | Complexity   | Dependencies                 |
| ----------------------------------------- | ------ | ------------ | ---------------------------- |
| `typedefs.js`                             | ~1,627 | JSDoc types  | None (should become `.d.ts`) |
| `server/services/LLMGateway/main.js`      | ~1,591 | Very Complex | Multiple providers           |
| `app/clients/BaseClient.js`               | ~1,476 | Very Complex | Core inheritance             |
| `server/services/ToolService.js`          | ~1,470 | Complex      | Tool orchestration           |
| `server/services/Files/process.js`        | ~1,166 | Moderate     | File handling                |
| `server/controllers/agents/client.js`     | ~1,196 | Moderate     | Agent client                 |
| `server/controllers/FormFilling/index.js` | ~1,095 | Moderate     | Form filling                 |

### Code Patterns Analysis

| Pattern                  | Count  | Migration Impact        |
| ------------------------ | ------ | ----------------------- |
| `module.exports`         | 448+   | Convert to ESM `export` |
| `require()` statements   | 3,128+ | Convert to `import`     |
| JSDoc `@typedef` imports | 294+   | Convert to TS imports   |
| Dynamic imports          | 0      | ✅ No blocking issues   |
| `any` type usage         | 0      | ✅ Good type discipline |

---

## Migration Strategy

### Option A: Incremental Migration (Recommended)

**Philosophy:** Migrate files only when touched for feature work. Continue the existing pattern where new code goes to `/packages/api`.

**Timeline:** 18-24 months (organically)

**Pros:**

- No dedicated migration sprints required
- Risk spread across regular development
- Natural testing through feature work
- No disruption to active development

**Cons:**

- Long timeline
- Mixed codebase for extended period
- Potential for inconsistent patterns

**Execution:**

1. When touching a JS file, convert it to TS
2. Update imports in dependent files
3. Run tests to validate
4. Commit as part of the feature PR

---

### Option B: Dedicated Migration Project

**Philosophy:** Dedicated team focuses solely on migration, independent of feature work.

**Timeline:** 12-18 months with 2-3 engineers

**Pros:**

- Faster completion
- Consistent patterns across converted code
- Can establish and enforce TS best practices

**Cons:**

- Diverts resources from feature work
- Requires dedicated engineers
- Higher upfront coordination cost

**Execution:**
See phased roadmap below.

---

## Phased Migration Roadmap (Option B)

### Phase 1: Foundation Setup

**Duration:** 2-3 weeks

**Goal:** Establish TypeScript infrastructure in `/api`

#### Tasks

1. **Create `/api/tsconfig.json`**

   ```json
   {
     "compilerOptions": {
       "target": "ES2020",
       "module": "CommonJS",
       "moduleResolution": "node",
       "strict": true,
       "allowJs": true,
       "checkJs": false,
       "noEmit": true,
       "esModuleInterop": true,
       "skipLibCheck": true,
       "forceConsistentCasingInFileNames": true,
       "resolveJsonModule": true,
       "declaration": true,
       "declarationMap": true,
       "sourceMap": true,
       "baseUrl": ".",
       "paths": {
         "@librechat/api": ["../packages/api/src"],
         "@librechat/data-provider": ["../packages/data-provider/src"],
         "@librechat/data-schemas": ["../packages/data-schemas/src"]
       }
     },
     "include": ["**/*.ts", "**/*.tsx"],
     "exclude": ["node_modules", "**/*.spec.ts"]
   }
   ```

2. **Convert `typedefs.js` to proper TypeScript declarations**
   - Create `/api/types/` directory
   - Split into domain-specific `.d.ts` files:
     - `api.d.ts` - API types
     - `models.d.ts` - Database model types
     - `services.d.ts` - Service interfaces
     - `express.d.ts` - Express extensions
   - Update imports across codebase

3. **Add TypeScript dependencies**

   ```bash
   npm install --save-dev typescript @types/node @types/express @types/jest
   ```

4. **Configure build pipeline**
   - Update `package.json` scripts
   - Add pre-commit hooks for TS validation
   - Configure CI/CD for TS compilation checks

**Success Criteria:**

- [ ] `npx tsc --noEmit` runs without errors on converted files
- [ ] Type declarations available for core interfaces
- [ ] Build pipeline supports incremental TS adoption

---

### Phase 2: Data Layer Migration

**Duration:** 3-4 weeks

**Goal:** Migrate database models and data utilities

#### Priority Order

| Priority | Directory | Files | Complexity |
| -------- | --------- | ----- | ---------- |
| 1        | `models/` | 39    | Moderate   |
| 2        | `db/`     | 5     | Simple     |
| 3        | `cache/`  | 10    | Simple     |

#### Tasks

1. **Migrate `models/*.js` files**
   - Convert Mongoose schemas with proper typing
   - Use `@librechat/data-schemas` patterns as reference
   - Generate typed model interfaces

   Example conversion:

   ```typescript
   // Before (models/Conversation.js)
   const Conversation = mongoose.model('Conversation', schema);

   // After (models/Conversation.ts)
   import type { Document, Model } from 'mongoose';

   interface IConversationDocument extends Document, IConversation {
     _id: Types.ObjectId;
   }

   interface IConversationModel extends Model<IConversationDocument> {
     findByUserId(userId: string): Promise<IConversationDocument[]>;
   }

   const Conversation = model<IConversationDocument, IConversationModel>('Conversation', schema);
   export default Conversation;
   ```

2. **Migrate `db/` utilities**
   - Connection management
   - Query helpers
   - Transaction utilities

3. **Migrate `cache/` layer**
   - Redis clients
   - Cache key generators
   - TTL management

**Success Criteria:**

- [ ] All models have proper TypeScript interfaces
- [ ] Database utilities are type-safe
- [ ] Existing tests pass

---

### Phase 3: Services Migration (Largest Phase)

**Duration:** 6-8 weeks

**Goal:** Migrate the service layer (156 files)

#### Priority Order by Complexity

**Week 1-2: Simple Services**

- `server/services/config/` - Configuration services
- `server/services/files/simple/` - Basic file operations
- `server/services/validation/` - Validation utilities

**Week 3-4: Moderate Services**

- `server/services/Files/process.js` (1,166 lines)
- `server/services/PermissionService.js` (31K bytes)
- `server/services/endpoint/` - Endpoint handlers

**Week 5-6: Complex Services**

- `server/services/ToolService.js` (1,470 lines)
- `server/services/Research/ResearchOrchestrator.js`
- `server/services/LLMGateway/*.js` (partial)

**Week 7-8: Very Complex Services**

- `server/services/LLMGateway/main.js` (1,591 lines)
- `server/services/Streaming/` - Streaming handlers
- Integration testing and fixes

#### Migration Pattern for Services

```typescript
// Before (server/services/SomeService.js)
const otherService = require('./OtherService');
class SomeService {
  async doSomething(data) {
    return otherService.process(data);
  }
}
module.exports = new SomeService();

// After (server/services/SomeService.ts)
import OtherService from './OtherService';
import type { ProcessInput, ProcessOutput } from '@librechat/data-provider';

interface SomeServiceInterface {
  doSomething(data: ProcessInput): Promise<ProcessOutput>;
}

class SomeService implements SomeServiceInterface {
  async doSomething(data: ProcessInput): Promise<ProcessOutput> {
    return OtherService.process(data);
  }
}

export default new SomeService();
```

**Success Criteria:**

- [ ] All services have proper interfaces
- [ ] Service dependencies are properly typed
- [ ] Integration tests pass

---

### Phase 4: Controllers & Routes Migration

**Duration:** 3-4 weeks

**Goal:** Migrate Express handlers and route definitions

#### Priority Order

| Priority | Directory             | Files | Complexity |
| -------- | --------------------- | ----- | ---------- |
| 1        | `server/routes/`      | ~30   | Simple     |
| 2        | `server/controllers/` | 61    | Moderate   |
| 3        | `strategies/`         | ~10   | Moderate   |

#### Tasks

1. **Create Express type augmentations**

   ```typescript
   // types/express.d.ts
   import type { User } from '@librechat/data-schemas';

   declare global {
     namespace Express {
       interface Request {
         user?: User;
         sessionId?: string;
       }
     }
   }
   ```

2. **Migrate route definitions**

   ```typescript
   // Before (server/routes/api.js)
   router.get('/conversations', requireAuth, getConversations);

   // After (server/routes/api.ts)
   import type { Router, RequestHandler } from 'express';
   import { getConversations } from '../controllers/conversations';

   const requireAuth: RequestHandler = (req, res, next) => {
     if (!req.user) return res.status(401).json({ error: 'Unauthorized' });
     next();
   };

   router.get('/conversations', requireAuth, getConversations);
   ```

3. **Migrate controllers**

   ```typescript
   // Before (server/controllers/conversations.js)
   async function getConversations(req, res) {
     const { userId } = req.user;
     const conversations = await Conversation.findByUserId(userId);
     res.json(conversations);
   }

   // After (server/controllers/conversations.ts)
   import type { Request, Response } from 'express';
   import Conversation from '../../models/Conversation';

   export async function getConversations(req: Request, res: Response): Promise<void> {
     const { userId } = req.user!;
     const conversations = await Conversation.findByUserId(userId);
     res.json(conversations);
   }
   ```

4. **Migrate authentication strategies**
   - Passport.js strategies
   - OAuth handlers
   - Session management

**Success Criteria:**

- [ ] All routes have proper typing
- [ ] Request/Response types are enforced
- [ ] Auth strategies are type-safe

---

### Phase 5: Client Layer Migration

**Duration:** 3-4 weeks

**Goal:** Migrate core client classes and app layer

#### Priority Order

| Priority | Directory                   | Files | Complexity   |
| -------- | --------------------------- | ----- | ------------ |
| 1        | `app/clients/prompts/`      | ~10   | Simple       |
| 2        | `app/clients/helpers/`      | ~8    | Simple       |
| 3        | `app/clients/BaseClient.js` | 1     | Very Complex |

#### Tasks

1. **Migrate prompt utilities**
   - Template functions
   - Prompt builders
   - Context generators

2. **Migrate helper utilities**
   - Message formatters
   - Stream processors
   - Response handlers

3. **Migrate `BaseClient.js` (most complex)**

   ```typescript
   // app/clients/BaseClient.ts
   import type { Agent, Message, Stream } from '@librechat/data-provider';

   interface BaseClientConfig {
     model: string;
     temperature?: number;
     maxTokens?: number;
   }

   abstract class BaseClient<TConfig extends BaseClientConfig = BaseClientConfig> {
     protected config: TConfig;

     constructor(config: TConfig) {
       this.config = config;
     }

     abstract sendMessage(message: Message): Promise<Stream>;
     abstract abort(): void;
   }

   export default BaseClient;
   ```

**Success Criteria:**

- [ ] Client inheritance hierarchy is properly typed
- [ ] Prompts and helpers are type-safe
- [ ] Integration with services works

---

### Phase 6: Final Cleanup & Validation

**Duration:** 2-3 weeks

**Goal:** Remove remaining JS files, validate migration

#### Tasks

1. **Audit remaining JS files**

   ```bash
   find api -name "*.js" -not -path "*/node_modules/*" | wc -l
   ```

2. **Remove `allowJs` from tsconfig**
   - Ensures no JS files remain
   - Forces full TS compliance

3. **Update all imports**
   - Replace `require()` with `import`
   - Remove CommonJS patterns
   - Update test imports

4. **Run full test suite**

   ```bash
   cd api && npm test
   ```

5. **Performance validation**
   - Benchmark TS vs JS performance
   - Ensure no regressions

**Success Criteria:**

- [ ] Zero `.js` files in `/api`
- [ ] All tests pass
- [ ] Type coverage > 95%
- [ ] No `any` types (except unavoidable cases)

---

## Effort Estimation

### By Phase

| Phase                 | Duration        | Effort (engineer-weeks) |
| --------------------- | --------------- | ----------------------- |
| 1. Foundation         | 2-3 weeks       | 6                       |
| 2. Data Layer         | 3-4 weeks       | 10                      |
| 3. Services           | 6-8 weeks       | 18                      |
| 4. Controllers/Routes | 3-4 weeks       | 10                      |
| 5. Clients            | 3-4 weeks       | 12                      |
| 6. Cleanup            | 2-3 weeks       | 6                       |
| **Total**             | **19-26 weeks** | **62 engineer-weeks**   |

### By Team Size

| Team Size   | Calendar Time | Notes                    |
| ----------- | ------------- | ------------------------ |
| 1 engineer  | 12-18 months  | Full-time dedication     |
| 2 engineers | 8-12 months   | Parallel tracks possible |
| 3 engineers | 6-9 months    | Optimal team size        |
| 5 engineers | 4-6 months    | Diminishing returns      |

---

## Risk Assessment

### High Risk

| Risk                              | Impact | Mitigation                                   |
| --------------------------------- | ------ | -------------------------------------------- |
| Breaking changes in core services | High   | Comprehensive test coverage before migration |
| Circular dependencies             | Medium | Use dependency injection, refactor if needed |
| Performance regression            | Medium | Benchmark before/after, profile hot paths    |

### Medium Risk

| Risk                  | Impact | Mitigation                            |
| --------------------- | ------ | ------------------------------------- |
| Type definition drift | Medium | Automate type generation from schemas |
| Import path issues    | Low    | Use path aliases in tsconfig          |
| Test compatibility    | Low    | Jest supports TS natively             |

### Low Risk

| Risk                     | Impact | Mitigation                                    |
| ------------------------ | ------ | --------------------------------------------- |
| Developer learning curve | Low    | TypeScript is widely known                    |
| Build time increase      | Low    | Use project references for incremental builds |

---

## Recommended Approach

### For This Project: **Hybrid Strategy**

Given the existing architecture and team velocity:

1. **Immediate Actions**
   - Set up `/api/tsconfig.json` with `allowJs: true`
   - Convert `typedefs.js` to proper `.d.ts` files
   - Establish "TS-first" policy for `/api` modifications

2. **Ongoing Work**
   - Convert files when touching them for features
   - Prioritize high-churn files first
   - Update CI to reject new JS files in `/api`

3. **Quarterly Migration Sprints**
   - Dedicate 2 weeks per quarter to bulk migration
   - Focus on one layer per sprint
   - Use remaining sprints for feature work

4. **Completion Target**
   - 18-month timeline for full migration
   - Quarterly checkpoints for progress review
   - Flexibility for feature priorities

---

## Checklist for Migration Progress

### Phase 1: Foundation

- [ ] Create `/api/tsconfig.json`
- [ ] Convert `typedefs.js` to `.d.ts` files
- [ ] Add TS dependencies
- [ ] Configure build pipeline

### Phase 2: Data Layer

- [ ] Migrate `models/*.js` (39 files)
- [ ] Migrate `db/*.js` (5 files)
- [ ] Migrate `cache/*.js` (10 files)

### Phase 3: Services

- [ ] Migrate `server/services/config/`
- [ ] Migrate `server/services/files/`
- [ ] Migrate `server/services/Files/process.js`
- [ ] Migrate `server/services/PermissionService.js`
- [ ] Migrate `server/services/ToolService.js`
- [ ] Migrate `server/services/LLMGateway/`
- [ ] Migrate remaining services

### Phase 4: Controllers/Routes

- [ ] Create Express type augmentations
- [ ] Migrate `server/routes/`
- [ ] Migrate `server/controllers/`
- [ ] Migrate `strategies/`

### Phase 5: Clients

- [ ] Migrate `app/clients/prompts/`
- [ ] Migrate `app/clients/helpers/`
- [ ] Migrate `app/clients/BaseClient.js`

### Phase 6: Cleanup

- [ ] Audit remaining JS files
- [ ] Remove `allowJs` from tsconfig
- [ ] Full test suite validation
- [ ] Performance benchmarking

---

## Appendix: File Counts by Directory

```
api/
├── app/clients/           34 JS files
├── cache/                 10 JS files
├── config/                 8 JS files
├── db/                     5 JS files
├── models/                39 JS files
├── server/
│   ├── controllers/       61 JS files
│   ├── routes/            30 JS files
│   └── services/         156 JS files
├── strategies/            10 JS files
└── test/                  13 test directories
```

---

## Appendix: Useful Commands

```bash
# Count JS files
find api -name "*.js" -not -path "*/node_modules/*" | wc -l

# Find files with CommonJS exports
grep -r "module.exports" api --include="*.js" | wc -l

# Find files with require statements
grep -r "require(" api --include="*.js" | wc -l

# Run TypeScript check
npx tsc --noEmit

# Run tests
cd api && npm test

# Check type coverage
npx type-coverage --at-least 95
```

---

_Document created: 2026-04-14_
_Last updated: 2026-04-14_
