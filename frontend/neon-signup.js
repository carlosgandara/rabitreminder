import { createAuthClient } from '@neon/auth';
import { setupGoogleSignIn } from './google-signin.js';

const preview = document.getElementById('neon-signup-preview');
setupGoogleSignIn(createAuthClient(preview.dataset.authUrl));
