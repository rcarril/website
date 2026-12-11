# Rodrigo Carril’s website

GitHub Pages publishes the root of the `gh-pages` branch. Edit `index.html` for the bio, paper list, and links. Use `style.css` for the layout and `assets/` for the portrait and affiliation logos.

## Update from a local checkout

1. Open a terminal in the website checkout. On the original Mac, it is `~/Documents/GitHub/website`.
2. Run `git switch gh-pages` and `git pull --ff-only`.
3. Edit the HTML or replace the relevant PDF. Keep an existing download’s filename when updating it so previously shared links continue to work.
4. Open `index.html` in a browser to preview the page. On a Mac, run `open index.html`.
5. Check `git status`, stage the intended files by name, commit, and push. For a homepage-only edit, run:

   ```sh
   git add index.html
   git commit -m "Update research list"
   git push origin gh-pages
   ```

Check the **Pages build and deployment** run in the repository’s Actions tab, then open the live page to verify the change.

## Set up another computer

```sh
git clone --branch gh-pages https://github.com/rcarril/website.git
cd website
```

The previous Google Sites path `/home/` forwards to the homepage.
