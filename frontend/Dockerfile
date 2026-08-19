# --- DocuMind frontend (Vite dev server) ---
# Dev-oriented image for docker-compose local development. A multi-stage
# production build (static assets served via nginx) is a future-phase
# improvement — see README "Future Phases".
FROM node:20-alpine

WORKDIR /app

COPY package.json ./
RUN npm install

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]
