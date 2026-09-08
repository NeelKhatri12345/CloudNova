# CloudNova Frontend

React + TypeScript + Vite frontend application.

## Features

- ⚛️ React 18
- 🔷 TypeScript
- ⚡ Vite for fast development
- 🎨 CSS Modules ready
- 🔄 React Router for routing
- 📦 Axios for API calls
- 🎯 Path aliases configured

## Project Structure

```
src/
├── components/     # Reusable UI components
├── pages/         # Page components
├── services/      # API clients and services
├── hooks/         # Custom React hooks
├── layouts/       # Layout components
└── types/         # TypeScript type definitions
```

## Getting Started

### Install Dependencies

```bash
npm install
```

### Development Server

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000)

### Build for Production

```bash
npm run build
```

### Preview Production Build

```bash
npm run preview
```

## Environment Variables

Create a `.env` file:

```env
VITE_API_URL=http://localhost:8000
```

## Path Aliases

The following path aliases are configured:

- `@/` → `./src/`
- `@components/` → `./src/components/`
- `@pages/` → `./src/pages/`
- `@services/` → `./src/services/`
- `@hooks/` → `./src/hooks/`
- `@layouts/` → `./src/layouts/`
- `@types/` → `./src/types/`

Example:
```typescript
import { apiClient } from '@services/api'
import Header from '@components/Header/Header'
```

## Code Style

- Use TypeScript for type safety
- Follow React best practices
- Use functional components with hooks
- Keep components small and focused
- Use custom hooks for reusable logic

## Available Scripts

- `npm run dev` - Start development server
- `npm run build` - Build for production
- `npm run lint` - Run ESLint
- `npm run preview` - Preview production build
- `npm run type-check` - Run TypeScript type checking
